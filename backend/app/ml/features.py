"""Feature engineering for the recommendation model.

The model input has four base columns:

0. Namespaced tag tokens (``star:xxx``, ``genre:yyy``, ``ext:zzz``, ...),
   stored as a single string joined by a private-use separator. A custom
   analyzer splits on that separator only, so actor names and tag values
   containing spaces stay intact.
1. Series prefix (categorical, unknown values are ignored at inference time).
2. Video length in minutes (numeric, imputed).
3. Release year (numeric, imputed).

When visual features are enabled the matrix gains a fifth column block of
``visual_dim`` numeric cover-embedding dimensions (columns ``4 .. 4+N-1``).

Records are materialised as a two-dimensional ``object`` numpy array so that
``ColumnTransformer`` can route each column without requiring pandas.
"""

from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import numpy as np
from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ExternalActivity, Item, ItemEmbedding, ItemInteraction, ItemRate, RateType
from app.services.external_importer import normalize_external_tag, parse_tags_json
from app.services.presenters import load_item_tags

TAG_SEPARATOR = "\x1f"
EMPTY_TAG_TOKEN = "tag:__none__"
MATRIX_COLUMNS = ("tags", "series_prefix", "length_minutes", "release_year")
VISUAL_MODALITY = "visual"
VISUAL_FEATURE_PREFIX = "visual:__dim_"
VISUAL_REASON_LABEL = "visual:封面画风特征"


@dataclass(slots=True)
class ItemFeatureRecord:
    """Feature values for a single item."""

    item_id: int
    fanhao: str
    tags: list[str] = field(default_factory=list)
    series_prefix: str | None = None
    length_minutes: int | None = None
    release_year: int | None = None
    label: int | None = None
    rated_at: datetime | None = None
    strength: int = 1
    visual_vector: list[float] | None = None
    external_tags: list[str] = field(default_factory=list)
    sample_weight_override: float | None = None

    @property
    def tag_text(self) -> str:
        """Return tags joined by a separator that never splits inside a token."""
        if not self.tags:
            return EMPTY_TAG_TOKEN
        return TAG_SEPARATOR.join(self.tags)

    def to_row(self) -> tuple[Any, Any, Any, Any]:
        return (
            self.tag_text,
            self.series_prefix or "",
            float(self.length_minutes) if self.length_minutes is not None else np.nan,
            float(self.release_year) if self.release_year is not None else np.nan,
        )

    @property
    def tag_set(self) -> set[str]:
        return set(self.tags)


def _tag_analyzer(document: Any) -> list[str]:
    """Split only on :data:`TAG_SEPARATOR` so tokens keep internal spaces."""
    if isinstance(document, bytes):  # pragma: no cover - defensive
        document = document.decode("utf-8", errors="replace")
    if not isinstance(document, str):  # pragma: no cover - defensive
        document = str(document)
    return [token for token in document.split(TAG_SEPARATOR) if token]


def to_dense(matrix: Any) -> Any:
    """Convert a possibly sparse matrix to a dense numpy array.

    Used by the histogram gradient-boosting candidate, which requires dense
    input. This lives at module level so joblib can pickle the pipeline.
    """
    if hasattr(matrix, "toarray"):
        return matrix.toarray()
    return np.asarray(matrix)


def _record_from_item(
    item: Item,
    tags: list[str],
    label: int | None,
    rated_at: datetime | None = None,
    strength: int = 1,
) -> ItemFeatureRecord:
    return ItemFeatureRecord(
        item_id=item.id,
        fanhao=item.fanhao,
        tags=sorted(tags),
        series_prefix=item.series_prefix,
        length_minutes=item.length_minutes,
        release_year=item.release_date.year if item.release_date is not None else None,
        label=label,
        rated_at=rated_at,
        strength=int(strength or 1),
    )


async def _tags_for(
    session: AsyncSession, item_ids: list[int]
) -> dict[int, list[str]]:
    mapping = await load_item_tags(session, item_ids)
    return {
        item_id: [f"{tag.type_}:{tag.value}" for tag in tags]
        for item_id, tags in mapping.items()
    }


def _parse_vector_json(raw: str | None) -> list[float] | None:
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return None
    if not isinstance(parsed, list) or not parsed:
        return None
    values: list[float] = []
    for entry in parsed:
        if isinstance(entry, bool) or not isinstance(entry, (int, float)):
            return None
        value = float(entry)
        if not math.isfinite(value):
            return None
        values.append(value)
    return values


async def _visual_vectors_for(
    session: AsyncSession, item_ids: list[int]
) -> tuple[dict[int, list[float]], int]:
    """Batch-load visual embeddings aligned to the majority valid dimension.

    Returns ``(vectors_by_item, majority_dim)``. When at least one embedding
    exists, every requested item id is present in the mapping: missing or
    dimension-mismatched vectors are filled with a zero vector so the feature
    matrix always has a consistent width.
    """
    if not item_ids:
        return {}, 0
    rows = (
        await session.scalars(
            select(ItemEmbedding).where(
                ItemEmbedding.modality == VISUAL_MODALITY,
                ItemEmbedding.item_id.in_(item_ids),
            )
        )
    ).all()
    parsed: dict[int, list[float]] = {}
    for row in rows:
        vector = _parse_vector_json(row.vector_json)
        if vector is None:
            continue
        parsed[row.item_id] = vector
    if not parsed:
        return {}, 0

    dim_counts = Counter(len(vector) for vector in parsed.values())
    majority_dim = max(dim_counts.items(), key=lambda pair: (pair[1], pair[0]))[0]
    zero_vector = [0.0] * majority_dim
    vectors: dict[int, list[float]] = {}
    for item_id in item_ids:
        vector = parsed.get(item_id)
        if vector is not None and len(vector) == majority_dim:
            vectors[item_id] = vector
        else:
            vectors[item_id] = list(zero_vector)
    return vectors, majority_dim


async def _external_tags_for(
    session: AsyncSession, item_ids: list[int]
) -> dict[int, list[str]]:
    """Batch-load ``ext:`` namespaced tokens from matched external activities."""
    if not item_ids:
        return {}
    rows = (
        await session.scalars(
            select(ExternalActivity).where(
                ExternalActivity.matched_item_id.in_(item_ids)
            )
        )
    ).all()
    tokens: dict[int, set[str]] = defaultdict(set)
    for row in rows:
        if row.matched_item_id is None:
            continue
        bucket = tokens[row.matched_item_id]
        for raw in (
            row.platform,
            row.activity_type,
            *parse_tags_json(row.tags_json),
        ):
            slug = normalize_external_tag(raw)
            if slug:
                bucket.add(f"ext:{slug}")
    return {item_id: sorted(values) for item_id, values in tokens.items()}


async def _enrich_records(
    session: AsyncSession,
    records: list[ItemFeatureRecord],
    *,
    use_external_tags: bool = False,
) -> list[ItemFeatureRecord]:
    if not records:
        return records
    item_ids = [record.item_id for record in records]
    vectors, visual_dim = await _visual_vectors_for(session, item_ids)
    external = (
        await _external_tags_for(session, item_ids) if use_external_tags else {}
    )
    for record in records:
        if visual_dim > 0:
            record.visual_vector = vectors.get(
                record.item_id, [0.0] * visual_dim
            )
        ext_tokens = external.get(record.item_id, [])
        if ext_tokens:
            record.external_tags = list(ext_tokens)
            record.tags = sorted(set(record.tags) | set(ext_tokens))
    return records


async def _load_joined_records(
    session: AsyncSession,
    rate_type: int,
    *,
    limit: int | None = None,
) -> list[ItemFeatureRecord]:
    stmt = (
        select(Item, ItemRate.rate_value, ItemRate.rated_at, ItemRate.strength)
        .join(ItemRate, ItemRate.item_id == Item.id)
        .where(ItemRate.rate_type == rate_type)
        .order_by(Item.id.asc())
    )
    if limit is not None:
        stmt = stmt.limit(limit)

    rows = (await session.execute(stmt)).all()
    tag_map = await _tags_for(session, [item.id for item, _value, _rated_at, _strength in rows])
    return [
        _record_from_item(
            item,
            tag_map.get(item.id, []),
            int(value),
            rated_at=rated_at,
            strength=int(strength or 1),
        )
        for item, value, rated_at, strength in rows
    ]


async def _load_skip_records(
    session: AsyncSession,
    *,
    threshold: int,
    weight: float,
    limit: int | None = None,
) -> list[ItemFeatureRecord]:
    """Load skipped-but-unrated items as weak negative samples."""
    stmt = (
        select(Item)
        .join(ItemInteraction, ItemInteraction.item_id == Item.id)
        .where(
            ItemInteraction.interaction_type == "skip",
            ItemInteraction.count >= int(threshold),
            ~exists(
                select(ItemRate.id).where(
                    ItemRate.item_id == Item.id,
                    ItemRate.rate_type == int(RateType.USER_RATE),
                )
            ),
        )
        .order_by(Item.id.asc())
    )
    if limit is not None:
        stmt = stmt.limit(limit)
    items = list((await session.scalars(stmt)).all())
    if not items:
        return []
    tag_map = await _tags_for(session, [item.id for item in items])
    records: list[ItemFeatureRecord] = []
    for item in items:
        record = _record_from_item(item, tag_map.get(item.id, []), 0)
        record.sample_weight_override = float(weight)
        records.append(record)
    return records


async def load_training_samples(
    session: AsyncSession,
    *,
    limit: int | None = None,
    include_skips: bool = True,
    skip_threshold: int = 2,
    skip_weight: float = 0.35,
    use_external_tags: bool = False,
) -> list[ItemFeatureRecord]:
    """Load user-rated items as labelled training samples.

    When *include_skips* is true, items with a skip interaction count of at
    least *skip_threshold* that have no explicit user rating are appended as
    weak negatives with ``sample_weight_override=skip_weight``.
    """
    records = await _load_joined_records(
        session, int(RateType.USER_RATE), limit=limit
    )
    if include_skips and int(skip_threshold) >= 1:
        remaining = None if limit is None else max(0, int(limit) - len(records))
        if remaining is None or remaining > 0:
            records.extend(
                await _load_skip_records(
                    session,
                    threshold=int(skip_threshold),
                    weight=float(skip_weight),
                    limit=remaining,
                )
            )
    return await _enrich_records(
        session, records, use_external_tags=use_external_tags
    )


async def load_system_rated_samples(
    session: AsyncSession, *, limit: int | None = None
) -> list[ItemFeatureRecord]:
    """Load historical system recommendations (used for recomputation)."""
    return await _load_joined_records(
        session, int(RateType.SYSTEM_RATE), limit=limit
    )


async def _load_unrated_records(
    session: AsyncSession,
    *,
    require_no_rate_at_all: bool,
    limit: int | None = None,
    use_external_tags: bool = False,
) -> list[ItemFeatureRecord]:
    if require_no_rate_at_all:
        condition = ~exists(select(ItemRate.id).where(ItemRate.item_id == Item.id))
    else:
        condition = ~exists(
            select(ItemRate.id).where(
                ItemRate.item_id == Item.id,
                ItemRate.rate_type == int(RateType.USER_RATE),
            )
        )

    stmt = select(Item).where(condition).order_by(Item.id.asc())
    if limit is not None:
        stmt = stmt.limit(limit)
    items = list((await session.scalars(stmt)).all())
    tag_map = await _tags_for(session, [item.id for item in items])
    records = [
        _record_from_item(item, tag_map.get(item.id, []), None) for item in items
    ]
    return await _enrich_records(
        session, records, use_external_tags=use_external_tags
    )


async def load_unrated_samples(
    session: AsyncSession,
    *,
    limit: int | None = None,
    use_external_tags: bool = False,
) -> list[ItemFeatureRecord]:
    """Load items that have not been labelled by the user yet.

    Items with an existing system prediction are included; callers may use
    :func:`load_new_unrated_samples` to only select never-scored items.
    """
    return await _load_unrated_records(
        session,
        require_no_rate_at_all=False,
        limit=limit,
        use_external_tags=use_external_tags,
    )


async def load_new_unrated_samples(
    session: AsyncSession,
    *,
    limit: int | None = None,
    use_external_tags: bool = False,
) -> list[ItemFeatureRecord]:
    """Load items without any rating row (freshly crawled items)."""
    return await _load_unrated_records(
        session,
        require_no_rate_at_all=True,
        limit=limit,
        use_external_tags=use_external_tags,
    )


async def load_recommendation_samples(
    session: AsyncSession,
    *,
    recompute_existing: bool = False,
    limit: int | None = None,
    use_external_tags: bool = False,
) -> list[ItemFeatureRecord]:
    """Select items to score, never including user-rated items."""
    if recompute_existing:
        return await load_unrated_samples(
            session, limit=limit, use_external_tags=use_external_tags
        )
    return await load_new_unrated_samples(
        session, limit=limit, use_external_tags=use_external_tags
    )


def records_to_matrix(
    records: list[ItemFeatureRecord],
    visual_dim: int = 0,
) -> np.ndarray:
    """Materialise records into the object matrix consumed by the pipeline.

    With ``visual_dim=0`` the matrix keeps the original four columns and is
    fully backwards compatible with v1.2 models.
    """
    visual_dim = max(0, int(visual_dim or 0))
    total_columns = len(MATRIX_COLUMNS) + visual_dim
    matrix = np.empty((len(records), total_columns), dtype=object)
    for index, record in enumerate(records):
        matrix[index, : len(MATRIX_COLUMNS)] = record.to_row()
        if visual_dim > 0:
            values = np.zeros(visual_dim, dtype=float)
            vector = record.visual_vector
            if vector:
                count = min(visual_dim, len(vector))
                if count:
                    try:
                        values[:count] = np.asarray(vector[:count], dtype=float)
                    except (TypeError, ValueError):
                        values[:] = 0.0
            for offset in range(visual_dim):
                matrix[index, len(MATRIX_COLUMNS) + offset] = float(values[offset])
    return matrix


def build_feature_transformer(
    *,
    scale_numeric: bool = True,
    visual_dim: int = 0,
    use_visual: bool = False,
    non_negative_visual: bool = False,
):
    """Build the ``ColumnTransformer`` shared by all candidate models."""
    from sklearn.compose import ColumnTransformer
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.impute import SimpleImputer
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import OneHotEncoder, StandardScaler

    numeric_steps: list[tuple[str, Any]] = [
        ("imputer", SimpleImputer(strategy="median")),
    ]
    if scale_numeric:
        numeric_steps.append(("scaler", StandardScaler()))

    transformers: list[tuple[str, Any, Any]] = [
        (
            "tags",
            TfidfVectorizer(
                analyzer=_tag_analyzer,
                token_pattern=None,
                lowercase=False,
                sublinear_tf=True,
            ),
            0,
        ),
        ("series", OneHotEncoder(handle_unknown="ignore"), [1]),
        ("num", Pipeline(numeric_steps), [2, 3]),
    ]

    if use_visual and visual_dim > 0:
        visual_steps: list[tuple[str, Any]] = [
            ("imputer", SimpleImputer(strategy="constant", fill_value=0.0)),
        ]
        if non_negative_visual:
            from sklearn.preprocessing import MinMaxScaler

            visual_steps.append(("scaler", MinMaxScaler()))
        else:
            visual_steps.append(("scaler", StandardScaler()))
        visual_columns = list(
            range(len(MATRIX_COLUMNS), len(MATRIX_COLUMNS) + int(visual_dim))
        )
        transformers.append(("visual", Pipeline(visual_steps), visual_columns))

    return ColumnTransformer(
        transformers=transformers,
        remainder="drop",
        sparse_threshold=0.3,
    )


def build_pipeline(
    estimator: Any,
    *,
    scale_numeric: bool = True,
    visual_dim: int = 0,
    use_visual: bool = False,
    non_negative_visual: bool = False,
):
    """Combine the feature transformer with a classifier."""
    from sklearn.pipeline import Pipeline

    return Pipeline(
        [
            (
                "features",
                build_feature_transformer(
                    scale_numeric=scale_numeric,
                    visual_dim=visual_dim,
                    use_visual=use_visual,
                    non_negative_visual=non_negative_visual,
                ),
            ),
            ("clf", estimator),
        ]
    )


def friendly_feature_name(raw_name: str) -> str:
    """Turn a sklearn output feature name into a user-facing label."""
    if raw_name.startswith("tags__"):
        return raw_name[len("tags__") :]
    if raw_name.startswith("series__"):
        value = raw_name[len("series__") :]
        if value.startswith("x1_"):
            value = value[len("x1_") :]
        return f"series:{value}"
    if raw_name == "num__x2":
        return "length_minutes"
    if raw_name == "num__x3":
        return "release_year"
    if raw_name.startswith("visual__"):
        suffix = raw_name[len("visual__") :]
        if suffix.startswith("x"):
            suffix = suffix[1:]
        return f"{VISUAL_FEATURE_PREFIX}{suffix}__"
    return raw_name


def extract_feature_names(pipeline: Any) -> list[str]:
    """Return friendly names aligned with the transformed feature columns."""
    transformer = pipeline.named_steps["features"]
    return [friendly_feature_name(str(name)) for name in transformer.get_feature_names_out()]


__all__ = [
    "EMPTY_TAG_TOKEN",
    "MATRIX_COLUMNS",
    "TAG_SEPARATOR",
    "VISUAL_FEATURE_PREFIX",
    "VISUAL_MODALITY",
    "VISUAL_REASON_LABEL",
    "ItemFeatureRecord",
    "build_feature_transformer",
    "build_pipeline",
    "extract_feature_names",
    "friendly_feature_name",
    "load_new_unrated_samples",
    "load_recommendation_samples",
    "load_system_rated_samples",
    "load_training_samples",
    "load_unrated_samples",
    "records_to_matrix",
    "to_dense",
]

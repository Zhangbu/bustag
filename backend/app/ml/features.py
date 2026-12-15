"""Feature engineering for the recommendation model.

The model input has four columns:

0. Namespaced tag tokens (``star:xxx``, ``genre:yyy``, ...), stored as a
   single string joined by a private-use separator. A custom analyzer splits
   on that separator only, so actor names and tag values containing spaces
   stay intact.
1. Series prefix (categorical, unknown values are ignored at inference time).
2. Video length in minutes (numeric, imputed).
3. Release year (numeric, imputed).

Records are materialised as a two-dimensional ``object`` numpy array so that
``ColumnTransformer`` can route each column without requiring pandas.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import numpy as np
from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Item, ItemRate, RateType
from app.services.presenters import load_item_tags

TAG_SEPARATOR = "\x1f"
EMPTY_TAG_TOKEN = "tag:__none__"
MATRIX_COLUMNS = ("tags", "series_prefix", "length_minutes", "release_year")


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


async def load_training_samples(
    session: AsyncSession, *, limit: int | None = None
) -> list[ItemFeatureRecord]:
    """Load user-rated items as labelled training samples."""
    return await _load_joined_records(
        session, int(RateType.USER_RATE), limit=limit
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
    return [
        _record_from_item(item, tag_map.get(item.id, []), None) for item in items
    ]


async def load_unrated_samples(
    session: AsyncSession, *, limit: int | None = None
) -> list[ItemFeatureRecord]:
    """Load items that have not been labelled by the user yet.

    Items with an existing system prediction are included; callers may use
    :func:`load_new_unrated_samples` to only select never-scored items.
    """
    return await _load_unrated_records(
        session, require_no_rate_at_all=False, limit=limit
    )


async def load_new_unrated_samples(
    session: AsyncSession, *, limit: int | None = None
) -> list[ItemFeatureRecord]:
    """Load items without any rating row (freshly crawled items)."""
    return await _load_unrated_records(
        session, require_no_rate_at_all=True, limit=limit
    )


async def load_recommendation_samples(
    session: AsyncSession,
    *,
    recompute_existing: bool = False,
    limit: int | None = None,
) -> list[ItemFeatureRecord]:
    """Select items to score, never including user-rated items."""
    if recompute_existing:
        return await load_unrated_samples(session, limit=limit)
    return await load_new_unrated_samples(session, limit=limit)


def records_to_matrix(records: list[ItemFeatureRecord]) -> np.ndarray:
    """Materialise records into the object matrix consumed by the pipeline."""
    matrix = np.empty((len(records), len(MATRIX_COLUMNS)), dtype=object)
    for index, record in enumerate(records):
        matrix[index, :] = record.to_row()
    return matrix


def build_feature_transformer(*, scale_numeric: bool = True):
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

    return ColumnTransformer(
        transformers=[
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
        ],
        remainder="drop",
        sparse_threshold=0.3,
    )


def build_pipeline(estimator: Any, *, scale_numeric: bool = True):
    """Combine the feature transformer with a classifier."""
    from sklearn.pipeline import Pipeline

    return Pipeline(
        [
            ("features", build_feature_transformer(scale_numeric=scale_numeric)),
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
    return raw_name


def extract_feature_names(pipeline: Any) -> list[str]:
    """Return friendly names aligned with the transformed feature columns."""
    transformer = pipeline.named_steps["features"]
    return [friendly_feature_name(str(name)) for name in transformer.get_feature_names_out()]


__all__ = [
    "EMPTY_TAG_TOKEN",
    "MATRIX_COLUMNS",
    "TAG_SEPARATOR",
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

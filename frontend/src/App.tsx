import { Navigate, Route, Routes } from "react-router-dom";

import { Layout } from "./components/Layout";
import { ProtectedRoute } from "./components/ProtectedRoute";
import { CollectionsPage } from "./pages/CollectionsPage";
import { ExternalPage } from "./pages/ExternalPage";
import { FollowingPage } from "./pages/FollowingPage";
import { LocalPage } from "./pages/LocalPage";
import { LoginPage } from "./pages/LoginPage";
import { ModelPage } from "./pages/ModelPage";
import { RecommendationsPage } from "./pages/RecommendationsPage";
import { RulesPage } from "./pages/RulesPage";
import { SearchPage } from "./pages/SearchPage";
import { SettingsPage } from "./pages/SettingsPage";
import { StatsPage } from "./pages/StatsPage";
import { TaggingPage } from "./pages/TaggingPage";
import { TasksPage } from "./pages/TasksPage";

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route
        path="/"
        element={
          <ProtectedRoute>
            <Layout />
          </ProtectedRoute>
        }
      >
        <Route index element={<RecommendationsPage />} />
        <Route path="tagging" element={<TaggingPage />} />
        <Route path="search" element={<SearchPage />} />
        <Route path="model" element={<ModelPage />} />
        <Route path="stats" element={<StatsPage />} />
        <Route path="collections" element={<CollectionsPage />} />
        <Route path="following" element={<FollowingPage />} />
        <Route path="external" element={<ExternalPage />} />
        <Route path="local" element={<LocalPage />} />
        <Route path="rules" element={<RulesPage />} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="tasks" element={<TasksPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

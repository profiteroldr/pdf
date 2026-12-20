import { StrictMode, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { isNative, needsServer } from "./api";
import { AppProvider, useApp } from "./app-context";
import Layout from "./components/Layout";
import { Spinner } from "./components/ui";
import Account from "./pages/Account";
import Admin from "./pages/Admin";
import Archive from "./pages/Archive";
import DocumentPage from "./pages/DocumentPage";
import Login from "./pages/Login";
import PageEditor from "./pages/PageEditor";
import Scan from "./pages/Scan";
import SearchPage from "./pages/SearchPage";
import "./styles.css";

function RequireAuth({ children, admin }: { children: ReactNode; admin?: boolean }) {
  const { user, ready } = useApp();
  const location = useLocation();
  if (needsServer()) return <Navigate to="/giris" replace />;
  if (!ready) {
    return (
      <div className="center-screen">
        <Spinner />
      </div>
    );
  }
  if (!user) return <Navigate to="/giris" replace state={{ from: location.pathname + location.search }} />;
  if (admin && user.role !== "admin") return <Navigate to="/" replace />;
  return <>{children}</>;
}

function App() {
  return (
    <Routes>
      <Route path="/giris" element={<Login />} />
      <Route
        element={
          <RequireAuth>
            <Layout />
          </RequireAuth>
        }
      >
        <Route index element={<Archive />} />
        <Route path="ara" element={<SearchPage />} />
        <Route path="tara" element={<Scan />} />
        <Route path="belge/:id" element={<DocumentPage />} />
        <Route path="sayfa/:id" element={<PageEditor />} />
        <Route path="hesap" element={<Account />} />
        <Route
          path="yonetim"
          element={
            <RequireAuth admin>
              <Admin />
            </RequireAuth>
          }
        />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

// Web'de çevrim dışı açılabilmesi için service worker (mobil uygulamada gerekmez).
if (!isNative && "serviceWorker" in navigator && import.meta.env.PROD) {
  void import("virtual:pwa-register").then(({ registerSW }) => registerSW({ immediate: true }));
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <AppProvider>
        <App />
      </AppProvider>
    </BrowserRouter>
  </StrictMode>,
);

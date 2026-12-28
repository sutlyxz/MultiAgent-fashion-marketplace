import type { PropsWithChildren } from "react";
import { Navigate } from "react-router-dom";
import { useMarketplace } from "../features/marketplace/MarketplaceContext";

export function AdminRoute({ children }: PropsWithChildren) {
  const { user, token } = useMarketplace();

  if (!token || !user) {
    return <Navigate to="/login" replace />;
  }

  if (user.role !== "admin") {
    return <Navigate to="/" replace />;
  }

  return <>{children}</>;
}

import { BrowserRouter, Route, Routes } from "react-router-dom";
import { AdminLayout } from "./components/AdminLayout";
import { AdminRoute } from "./components/AdminRoute";
import { SiteLayout } from "./components/SiteLayout";
import { MarketplaceProvider } from "./features/marketplace/MarketplaceContext";
import { AdminOrdersPage } from "./pages/admin/AdminOrdersPage";
import { AdminOverviewPage } from "./pages/admin/AdminOverviewPage";
import { AdminProductsPage } from "./pages/admin/AdminProductsPage";
import { AdminUsersPage } from "./pages/admin/AdminUsersPage";
import {
  CartPage,
  CheckoutPage,
  HomePage,
  LoginPage,
  MyOrdersPage,
  NotFoundPage,
  OrderDetailPage,
  OrderSuccessPage,
  OrderTrackingPage,
  PaymentPage,
  ProductDetailPage,
  ProductsPage,
  ProfilePage,
  RegisterPage,
  SellerProductsPage,
} from "./pages/Pages";

export default function App() {
  return (
    <MarketplaceProvider>
      <BrowserRouter future={{ v7_relativeSplatPath: true, v7_startTransition: true }}>
        <Routes>
          <Route element={<SiteLayout />}>
            <Route index element={<HomePage />} />
            <Route path="products" element={<ProductsPage />} />
            <Route path="products/:productId" element={<ProductDetailPage />} />
            <Route path="cart" element={<CartPage />} />
            <Route path="login" element={<LoginPage />} />
            <Route path="register" element={<RegisterPage />} />
            <Route path="checkout" element={<CheckoutPage />} />
            <Route path="order-success" element={<OrderSuccessPage />} />
            <Route path="account/orders" element={<MyOrdersPage />} />
            <Route path="account/orders/:orderId" element={<OrderDetailPage />} />
            <Route path="account/orders/:orderId/track" element={<OrderTrackingPage />} />
            <Route path="account/orders/:orderId/pay" element={<PaymentPage />} />
            <Route path="account/profile" element={<ProfilePage />} />
            <Route path="seller" element={<SellerProductsPage />} />
            <Route path="seller/products" element={<SellerProductsPage />} />
            <Route path="*" element={<NotFoundPage />} />
          </Route>
          <Route
            path="admin"
            element={
              <AdminRoute>
                <AdminLayout />
              </AdminRoute>
            }
          >
            <Route index element={<AdminOverviewPage />} />
            <Route path="products" element={<AdminProductsPage />} />
            <Route path="orders" element={<AdminOrdersPage />} />
            <Route path="users" element={<AdminUsersPage />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </MarketplaceProvider>
  );
}

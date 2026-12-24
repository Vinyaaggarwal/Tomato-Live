import React from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AuthProvider, getHomeRouteForRole, useAuth } from "./context/AuthContext";
import { CartProvider } from "./context/CartContext";
import { ThemeProvider } from "./context/ThemeContext";
import { ToastProvider } from "./context/ToastContext";
import { ProtectedRoute } from "./components/ProtectedRoute";
import { LoginPage } from "./pages/LoginPage";
import { RegisterPage } from "./pages/RegisterPage";
import {
  CustomerCart,
  CustomerCheckout,
  CustomerDashboard,
  CustomerOrderDetail,
  CustomerOrders,
  CustomerRestaurants,
  CustomerSupport,
  CustomerTrack,
} from "./pages/customer/CustomerPages";
import {
  RestaurantAnalytics,
  RestaurantDashboard,
  RestaurantMenu,
  RestaurantOrders,
} from "./pages/restaurant/RestaurantPages";
import {
  RiderDashboard,
  RiderDeliveries,
  RiderHistory,
  RiderOffers,
} from "./pages/rider/RiderPages";
import {
  AdminAnalytics,
  AdminDashboard,
  AdminDispatch,
  AdminLiveMap,
  AdminOrders,
  AdminRiders,
  AdminSimulator,
} from "./pages/admin/AdminPages";

const RootRedirect: React.FC = () => {
  const { user, loading } = useAuth();
  if (loading) return null;
  return <Navigate to={user ? getHomeRouteForRole(user.role) : "/login"} replace />;
};

export const App: React.FC = () => (
  <ThemeProvider>
    <ToastProvider>
      <AuthProvider>
        <CartProvider>
          <BrowserRouter>
            <Routes>
              <Route path="/" element={<RootRedirect />} />
              <Route path="/login" element={<LoginPage />} />
              <Route path="/register" element={<RegisterPage />} />

              {/* Customer Portal */}
              <Route path="/customer/dashboard" element={<ProtectedRoute allowedRoles={["CUSTOMER"]}><CustomerDashboard /></ProtectedRoute>} />
              <Route path="/customer/restaurants" element={<ProtectedRoute allowedRoles={["CUSTOMER"]}><CustomerRestaurants /></ProtectedRoute>} />
              <Route path="/customer/cart" element={<ProtectedRoute allowedRoles={["CUSTOMER"]}><CustomerCart /></ProtectedRoute>} />
              <Route path="/customer/checkout" element={<ProtectedRoute allowedRoles={["CUSTOMER"]}><CustomerCheckout /></ProtectedRoute>} />
              <Route path="/customer/orders" element={<ProtectedRoute allowedRoles={["CUSTOMER"]}><CustomerOrders /></ProtectedRoute>} />
              <Route path="/customer/orders/:id" element={<ProtectedRoute allowedRoles={["CUSTOMER"]}><CustomerOrderDetail /></ProtectedRoute>} />
              <Route path="/customer/track/:id" element={<ProtectedRoute allowedRoles={["CUSTOMER"]}><CustomerTrack /></ProtectedRoute>} />
              <Route path="/customer/support" element={<ProtectedRoute allowedRoles={["CUSTOMER"]}><CustomerSupport /></ProtectedRoute>} />

              {/* Restaurant Portal */}
              <Route path="/restaurant/dashboard" element={<ProtectedRoute allowedRoles={["RESTAURANT"]}><RestaurantDashboard /></ProtectedRoute>} />
              <Route path="/restaurant/orders" element={<ProtectedRoute allowedRoles={["RESTAURANT"]}><RestaurantOrders /></ProtectedRoute>} />
              <Route path="/restaurant/menu" element={<ProtectedRoute allowedRoles={["RESTAURANT"]}><RestaurantMenu /></ProtectedRoute>} />
              <Route path="/restaurant/analytics" element={<ProtectedRoute allowedRoles={["RESTAURANT"]}><RestaurantAnalytics /></ProtectedRoute>} />

              {/* Rider Portal */}
              <Route path="/rider/dashboard" element={<ProtectedRoute allowedRoles={["RIDER"]}><RiderDashboard /></ProtectedRoute>} />
              <Route path="/rider/offers" element={<ProtectedRoute allowedRoles={["RIDER"]}><RiderOffers /></ProtectedRoute>} />
              <Route path="/rider/deliveries" element={<ProtectedRoute allowedRoles={["RIDER"]}><RiderDeliveries /></ProtectedRoute>} />
              <Route path="/rider/history" element={<ProtectedRoute allowedRoles={["RIDER"]}><RiderHistory /></ProtectedRoute>} />

              {/* Admin Portal */}
              <Route path="/admin/dashboard" element={<ProtectedRoute allowedRoles={["ADMIN"]}><AdminDashboard /></ProtectedRoute>} />
              <Route path="/admin/live-map" element={<ProtectedRoute allowedRoles={["ADMIN"]}><AdminLiveMap /></ProtectedRoute>} />
              <Route path="/admin/dispatch" element={<ProtectedRoute allowedRoles={["ADMIN"]}><AdminDispatch /></ProtectedRoute>} />
              <Route path="/admin/orders" element={<ProtectedRoute allowedRoles={["ADMIN"]}><AdminOrders /></ProtectedRoute>} />
              <Route path="/admin/riders" element={<ProtectedRoute allowedRoles={["ADMIN"]}><AdminRiders /></ProtectedRoute>} />
              <Route path="/admin/analytics" element={<ProtectedRoute allowedRoles={["ADMIN"]}><AdminAnalytics /></ProtectedRoute>} />
              <Route path="/admin/simulator" element={<ProtectedRoute allowedRoles={["ADMIN"]}><AdminSimulator /></ProtectedRoute>} />

              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </BrowserRouter>
        </CartProvider>
      </AuthProvider>
    </ToastProvider>
  </ThemeProvider>
);

export default App;

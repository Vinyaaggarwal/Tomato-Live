export type UserRole = "CUSTOMER" | "RESTAURANT" | "RIDER" | "ADMIN";

export type OrderStatus =
  | "PLACED"
  | "ACCEPTED"
  | "READY"
  | "PICKED_UP"
  | "DELIVERED"
  | "CANCELLED";

export interface User {
  id: string;
  email: string;
  full_name: string;
  phone?: string | null;
  role: UserRole;
  is_active: boolean;
  customer_id?: string | null;
  restaurant_id?: string | null;
  rider_id?: string | null;
}

export interface MenuItem {
  id: string;
  restaurant_id: string;
  name: string;
  description?: string | null;
  category: string;
  price_cents: number;
  is_available: boolean;
  image_url?: string | null;
}

export interface Restaurant {
  id: string;
  owner_user_id: string;
  name: string;
  description?: string | null;
  cuisine: string;
  address: string;
  lat: number;
  lng: number;
  is_open: boolean;
  avg_prep_minutes: number;
  menu_items?: MenuItem[];
}

export interface OrderItem {
  id: string;
  menu_item_id: string;
  name_snapshot: string;
  unit_price_cents: number;
  quantity: number;
}

export interface OrderStatusHistoryItem {
  id: string;
  from_status?: OrderStatus | null;
  to_status: OrderStatus;
  reason?: string | null;
  created_at: string;
}

export interface Order {
  id: string;
  customer_id: string;
  restaurant_id: string;
  assigned_rider_id?: string | null;
  status: OrderStatus;
  payment_status: string;
  total: number;
  total_cents: number;
  delivery_address: string;
  delivery_lat: number;
  delivery_lng: number;
  notes?: string | null;
  created_at: string;
  updated_at: string;
  ready_at?: string | null;
  picked_up_at?: string | null;
  delivered_at?: string | null;
  cancelled_at?: string | null;
  items: OrderItem[];
  status_history: OrderStatusHistoryItem[];
}

export interface TrackingSnapshot {
  order_id: string;
  status: OrderStatus;
  assigned_rider_id?: string | null;
  rider_name?: string | null;
  rider_lat?: number | null;
  rider_lng?: number | null;
  rider_last_seen?: number | null;
  restaurant_name?: string | null;
  restaurant_lat: number;
  restaurant_lng: number;
  delivery_lat: number;
  delivery_lng: number;
  eta_minutes?: number | null;
  eta_note: string;
  timestamp: number;
}

export interface RiderOffer {
  offer_id: string;
  order_id: string;
  restaurant_id?: string | null;
  restaurant_name?: string | null;
  restaurant_lat?: number | null;
  restaurant_lng?: number | null;
  delivery_address?: string | null;
  delivery_lat?: number | null;
  delivery_lng?: number | null;
  expires_at?: string | null;
  status: string;
}

export interface CartItem {
  menuItem: MenuItem;
  restaurant: Restaurant;
  quantity: number;
}

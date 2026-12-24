import React, { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  Bot,
  Clock,
  CreditCard,
  LayoutDashboard,
  MapPin,
  Minus,
  Navigation,
  Plus,
  ShoppingCart,
  Store,
  Trash2,
  UtensilsCrossed,
} from "lucide-react";
import { DashboardLayout, NavItem } from "../../layouts/DashboardLayout";
import { API_BASE_URL, api, extractErrorMessage } from "../../services/api";
import { Order, Restaurant, TrackingSnapshot } from "../../types";
import { useCart } from "../../context/CartContext";
import { useToast } from "../../context/ToastContext";
import { useAuth } from "../../context/AuthContext";
import { StatusBadge } from "../../components/StatusBadge";
import { OrderTimeline } from "../../components/OrderTimeline";
import { LeafletMap, MapMarker } from "../../components/LeafletMap";
import { FloatingSupportWidget } from "../../components/FloatingSupportWidget";

const CUSTOMER_NAV: NavItem[] = [
  { label: "Dashboard", to: "/customer/dashboard", icon: LayoutDashboard },
  { label: "Restaurants", to: "/customer/restaurants", icon: Store },
  { label: "Cart", to: "/customer/cart", icon: ShoppingCart },
  { label: "My Orders", to: "/customer/orders", icon: UtensilsCrossed },
  { label: "AI Support", to: "/customer/support", icon: Bot },
];

const CustomerShell: React.FC<{ title: string; children: React.ReactNode }> = ({
  title,
  children,
}) => (
  <DashboardLayout title={title} navItems={CUSTOMER_NAV}>
    {children}
    <FloatingSupportWidget />
  </DashboardLayout>
);

export const CustomerDashboard: React.FC = () => {
  const [orders, setOrders] = useState<Order[]>([]);
  const [restaurants, setRestaurants] = useState<Restaurant[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    Promise.all([api.get<Order[]>("/api/orders"), api.get<Restaurant[]>("/api/restaurants")])
      .then(([o, r]) => {
        setOrders(o.data);
        setRestaurants(r.data);
      })
      .finally(() => setLoading(false));
  }, []);

  const active = orders.filter((o) => !["DELIVERED", "CANCELLED"].includes(o.status));

  return (
    <CustomerShell title="Customer Dashboard">
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 mb-6">
        <div className="bg-white dark:bg-charcoal-900 p-5 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-sm">
          <p className="text-xs text-slate-500 uppercase font-semibold">Active Orders</p>
          <p className="text-3xl font-bold mt-1 text-tomato-500">{active.length}</p>
        </div>
        <div className="bg-white dark:bg-charcoal-900 p-5 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-sm">
          <p className="text-xs text-slate-500 uppercase font-semibold">Total Orders</p>
          <p className="text-3xl font-bold mt-1">{orders.length}</p>
        </div>
        <div className="bg-white dark:bg-charcoal-900 p-5 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-sm">
          <p className="text-xs text-slate-500 uppercase font-semibold">Open Restaurants</p>
          <p className="text-3xl font-bold mt-1 text-emerald-500">
            {restaurants.filter((r) => r.is_open).length}
          </p>
        </div>
      </div>

      <div className="bg-white dark:bg-charcoal-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-5">
        <div className="flex items-center justify-between mb-4">
          <h2 className="font-bold text-base">Active Deliveries</h2>
          <Link to="/customer/restaurants" className="text-sm text-tomato-500 font-semibold">
            Order Food →
          </Link>
        </div>
        {loading ? (
          <div className="h-24 animate-pulse bg-slate-100 dark:bg-charcoal-800 rounded-xl" />
        ) : active.length === 0 ? (
          <p className="text-sm text-slate-500 py-6 text-center">
            No active orders right now. Browse restaurants to place an order!
          </p>
        ) : (
          <div className="space-y-3">
            {active.map((o) => (
              <div
                key={o.id}
                className="flex flex-wrap items-center justify-between gap-3 p-4 rounded-xl border border-slate-100 dark:border-slate-800 bg-slate-50/70 dark:bg-charcoal-800/50"
              >
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-bold text-sm">Order #{o.id.slice(0, 8)}</span>
                    <StatusBadge status={o.status} />
                  </div>
                  <p className="text-xs text-slate-500 mt-1">{o.delivery_address} • ₹{o.total}</p>
                </div>
                <div className="flex gap-2">
                  <Link
                    to={`/customer/track/${o.id}`}
                    className="px-3.5 py-2 rounded-xl bg-tomato-500 text-white text-xs font-semibold hover:bg-tomato-600"
                  >
                    Live Track
                  </Link>
                  <Link
                    to={`/customer/orders/${o.id}`}
                    className="px-3.5 py-2 rounded-xl border border-slate-200 dark:border-slate-700 text-xs font-semibold"
                  >
                    Details
                  </Link>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </CustomerShell>
  );
};

export const CustomerRestaurants: React.FC = () => {
  const [restaurants, setRestaurants] = useState<Restaurant[]>([]);
  const [selected, setSelected] = useState<Restaurant | null>(null);
  const [loading, setLoading] = useState(true);
  const { addItem } = useCart();
  const { showToast } = useToast();

  useEffect(() => {
    api.get<Restaurant[]>("/api/restaurants").then((res) => {
      setRestaurants(res.data);
      if (res.data.length > 0) {
        api.get<Restaurant>(`/api/restaurants/${res.data[0].id}`).then((d) => setSelected(d.data));
      }
    }).finally(() => setLoading(false));
  }, []);

  const selectRestaurant = async (id: string) => {
    const res = await api.get<Restaurant>(`/api/restaurants/${id}`);
    setSelected(res.data);
  };

  return (
    <CustomerShell title="Browse Restaurants & Menus">
      {loading ? (
        <div className="h-48 animate-pulse bg-slate-200 dark:bg-charcoal-800 rounded-2xl" />
      ) : (
        <div className="grid lg:grid-cols-3 gap-6">
          <div className="space-y-3">
            {restaurants.map((r) => (
              <button
                key={r.id}
                onClick={() => selectRestaurant(r.id)}
                className={`w-full text-left p-4 rounded-2xl border transition-all ${
                  selected?.id === r.id
                    ? "bg-tomato-50/60 dark:bg-tomato-500/10 border-tomato-500"
                    : "bg-white dark:bg-charcoal-900 border-slate-200 dark:border-slate-800"
                }`}
              >
                <div className="flex justify-between items-start">
                  <h3 className="font-bold">{r.name}</h3>
                  <span className="text-xs px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-700">
                    {r.avg_prep_minutes}m prep
                  </span>
                </div>
                <p className="text-xs text-slate-500 mt-1">{r.cuisine} • {r.address}</p>
              </button>
            ))}
          </div>

          <div className="lg:col-span-2 bg-white dark:bg-charcoal-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-5">
            {selected ? (
              <>
                <div className="flex items-center justify-between border-b border-slate-100 dark:border-slate-800 pb-4 mb-4">
                  <div>
                    <h2 className="text-xl font-bold">{selected.name}</h2>
                    <p className="text-xs text-slate-500">{selected.address}</p>
                  </div>
                  <Link
                    to="/customer/cart"
                    className="px-4 py-2 rounded-xl bg-tomato-500 text-white text-xs font-semibold"
                  >
                    View Cart →
                  </Link>
                </div>
                <div className="grid sm:grid-cols-2 gap-4">
                  {(selected.menu_items || []).map((item) => (
                    <div
                      key={item.id}
                      className="p-4 rounded-xl border border-slate-100 dark:border-slate-800 flex flex-col justify-between gap-3"
                    >
                      <div>
                        <div className="flex justify-between items-start">
                          <h4 className="font-semibold text-sm">{item.name}</h4>
                          <span className="font-bold text-sm text-tomato-500">
                            ₹{(item.price_cents / 100).toFixed(0)}
                          </span>
                        </div>
                        <p className="text-xs text-slate-500 mt-1">
                          {item.description || item.category}
                        </p>
                      </div>
                      <button
                        disabled={!item.is_available}
                        onClick={() => {
                          addItem(item, selected);
                          showToast(`Added ${item.name} to cart`, "success");
                        }}
                        className="w-full py-2 rounded-xl bg-charcoal-900 dark:bg-tomato-500 text-white text-xs font-semibold hover:opacity-90 disabled:opacity-40"
                      >
                        {item.is_available ? "+ Add to Cart" : "Unavailable"}
                      </button>
                    </div>
                  ))}
                </div>
              </>
            ) : (
              <p className="text-sm text-slate-500">Select a restaurant to view its menu.</p>
            )}
          </div>
        </div>
      )}
    </CustomerShell>
  );
};

export const CustomerCart: React.FC = () => {
  const { items, restaurant, updateQuantity, clearCart, totalCents } = useCart();

  return (
    <CustomerShell title="Your Cart">
      <div className="max-w-2xl mx-auto bg-white dark:bg-charcoal-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-6">
        {items.length === 0 ? (
          <div className="text-center py-10">
            <p className="text-slate-500 mb-4">Your cart is empty.</p>
            <Link
              to="/customer/restaurants"
              className="px-4 py-2.5 rounded-xl bg-tomato-500 text-white text-sm font-semibold"
            >
              Browse Restaurants
            </Link>
          </div>
        ) : (
          <>
            <div className="flex items-center justify-between mb-4 pb-3 border-b border-slate-100 dark:border-slate-800">
              <h2 className="font-bold">From {restaurant?.name}</h2>
              <button onClick={clearCart} className="text-xs text-red-500 flex items-center gap-1">
                <Trash2 className="w-3.5 h-3.5" /> Clear
              </button>
            </div>
            <div className="space-y-3 mb-6">
              {items.map((ci) => (
                <div key={ci.menuItem.id} className="flex items-center justify-between">
                  <div>
                    <p className="font-semibold text-sm">{ci.menuItem.name}</p>
                    <p className="text-xs text-slate-500">₹{(ci.menuItem.price_cents / 100).toFixed(0)} each</p>
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      onClick={() => updateQuantity(ci.menuItem.id, ci.quantity - 1)}
                      className="p-1.5 rounded-lg border border-slate-200 dark:border-slate-700"
                    >
                      <Minus className="w-3.5 h-3.5" />
                    </button>
                    <span className="w-6 text-center text-sm font-bold">{ci.quantity}</span>
                    <button
                      onClick={() => updateQuantity(ci.menuItem.id, ci.quantity + 1)}
                      className="p-1.5 rounded-lg border border-slate-200 dark:border-slate-700"
                    >
                      <Plus className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              ))}
            </div>
            <div className="flex items-center justify-between pt-4 border-t border-slate-100 dark:border-slate-800">
              <div>
                <span className="text-xs text-slate-500">Total</span>
                <p className="text-2xl font-bold">₹{(totalCents / 100).toFixed(2)}</p>
              </div>
              <Link
                to="/customer/checkout"
                className="px-6 py-3 rounded-xl bg-tomato-500 hover:bg-tomato-600 text-white font-semibold text-sm"
              >
                Proceed to Checkout →
              </Link>
            </div>
          </>
        )}
      </div>
    </CustomerShell>
  );
};

export const CustomerCheckout: React.FC = () => {
  const { items, restaurant, totalCents, clearCart } = useCart();
  const { showToast } = useToast();
  const navigate = useNavigate();
  const [address, setAddress] = useState("Connaught Place, Block B, New Delhi");
  const [lat, setLat] = useState(28.622);
  const [lng, setLng] = useState(77.218);
  const [submitting, setSubmitting] = useState(false);

  const placeAndPay = async () => {
    if (!restaurant || items.length === 0) return;
    setSubmitting(true);
    try {
      const idemKey = crypto.randomUUID();
      const orderRes = await api.post<Order>(
        "/api/orders",
        {
          restaurant_id: restaurant.id,
          items: items.map((i) => ({ menu_item_id: i.menuItem.id, quantity: i.quantity })),
          delivery_address: address,
          delivery_lat: lat,
          delivery_lng: lng,
        },
        { headers: { "Idempotency-Key": idemKey } }
      );
      await api.post("/api/payments/mock-pay", { order_id: orderRes.data.id });
      clearCart();
      showToast("Order placed and payment confirmed!", "success");
      navigate(`/customer/track/${orderRes.data.id}`);
    } catch (err) {
      showToast(extractErrorMessage(err), "error");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <CustomerShell title="Checkout & Delivery Location">
      <div className="grid lg:grid-cols-2 gap-6">
        <div className="bg-white dark:bg-charcoal-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-5">
          <h2 className="font-bold mb-2 flex items-center gap-2">
            <MapPin className="w-4 h-4 text-tomato-500" />
            Click Map to Pin Delivery Location
          </h2>
          <LeafletMap
            center={[lat, lng]}
            markers={[
              { id: "dest", lat, lng, label: "Delivery Destination", color: "#10B981" },
              ...(restaurant
                ? [{ id: "rest", lat: restaurant.lat, lng: restaurant.lng, label: restaurant.name, color: "#FF6B35" }]
                : []),
            ]}
            onMapClick={(newLat, newLng) => {
              setLat(Number(newLat.toFixed(5)));
              setLng(Number(newLng.toFixed(5)));
            }}
          />
          <p className="text-xs text-slate-500 mt-2">
            Selected coordinates: {lat}, {lng}
          </p>
        </div>

        <div className="bg-white dark:bg-charcoal-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-6 space-y-4">
          <h2 className="font-bold text-lg">Order Summary</h2>
          <div>
            <label className="block text-xs font-semibold text-slate-500 mb-1">Delivery Address</label>
            <input
              value={address}
              onChange={(e) => setAddress(e.target.value)}
              className="w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-charcoal-800 px-3.5 py-2.5 text-sm"
            />
          </div>
          <div className="p-4 rounded-xl bg-slate-50 dark:bg-charcoal-800 space-y-2 text-sm">
            {items.map((i) => (
              <div key={i.menuItem.id} className="flex justify-between">
                <span>{i.quantity}x {i.menuItem.name}</span>
                <span>₹{((i.menuItem.price_cents * i.quantity) / 100).toFixed(2)}</span>
              </div>
            ))}
            <div className="border-t border-slate-200 dark:border-slate-700 pt-2 flex justify-between font-bold text-base">
              <span>Total</span>
              <span>₹{(totalCents / 100).toFixed(2)}</span>
            </div>
          </div>
          <button
            disabled={submitting || items.length === 0}
            onClick={placeAndPay}
            className="w-full flex items-center justify-center gap-2 py-3 rounded-xl bg-tomato-500 hover:bg-tomato-600 text-white font-semibold disabled:opacity-50"
          >
            <CreditCard className="w-4 h-4" />
            {submitting ? "Processing Payment..." : "Place Order & Pay Now"}
          </button>
        </div>
      </div>
    </CustomerShell>
  );
};

export const CustomerOrders: React.FC = () => {
  const [orders, setOrders] = useState<Order[]>([]);
  const { showToast } = useToast();

  const load = () => {
    api.get<Order[]>("/api/orders").then((res) => setOrders(res.data));
  };

  useEffect(() => {
    load();
  }, []);

  const cancelOrder = async (id: string) => {
    try {
      await api.post(`/api/orders/${id}/status`, { status: "CANCELLED", reason: "Customer cancelled" });
      showToast("Order cancelled", "info");
      load();
    } catch (err) {
      showToast(extractErrorMessage(err), "error");
    }
  };

  return (
    <CustomerShell title="Order History">
      <div className="space-y-3">
        {orders.map((o) => (
          <div
            key={o.id}
            className="bg-white dark:bg-charcoal-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-5 flex flex-wrap items-center justify-between gap-4"
          >
            <div>
              <div className="flex items-center gap-2.5">
                <span className="font-bold">#{o.id.slice(0, 8)}</span>
                <StatusBadge status={o.status} />
                <span className="text-xs px-2 py-0.5 rounded bg-slate-100 dark:bg-charcoal-800">
                  Pay: {o.payment_status}
                </span>
              </div>
              <p className="text-xs text-slate-500 mt-1">
                {o.delivery_address} • ₹{o.total} • {new Date(o.created_at).toLocaleString()}
              </p>
            </div>
            <div className="flex gap-2">
              {["PLACED", "ACCEPTED", "READY"].includes(o.status) && (
                <button
                  onClick={() => cancelOrder(o.id)}
                  className="px-3 py-2 rounded-xl border border-red-200 text-red-600 text-xs font-semibold hover:bg-red-50"
                >
                  Cancel
                </button>
              )}
              <Link
                to={`/customer/track/${o.id}`}
                className="px-3.5 py-2 rounded-xl bg-tomato-500 text-white text-xs font-semibold"
              >
                Track
              </Link>
              <Link
                to={`/customer/orders/${o.id}`}
                className="px-3.5 py-2 rounded-xl border border-slate-200 dark:border-slate-700 text-xs font-semibold"
              >
                Details
              </Link>
            </div>
          </div>
        ))}
      </div>
    </CustomerShell>
  );
};

export const CustomerOrderDetail: React.FC = () => {
  const { id } = useParams();
  const [order, setOrder] = useState<Order | null>(null);

  useEffect(() => {
    if (id) api.get<Order>(`/api/orders/${id}`).then((r) => setOrder(r.data));
  }, [id]);

  return (
    <CustomerShell title="Order Details">
      {order ? (
        <div className="bg-white dark:bg-charcoal-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-6 space-y-6">
          <div className="flex flex-wrap justify-between items-center gap-3">
            <div>
              <h2 className="text-xl font-bold">Order #{order.id.slice(0, 8)}</h2>
              <p className="text-xs text-slate-500">{order.delivery_address}</p>
            </div>
            <div className="flex items-center gap-2">
              <StatusBadge status={order.status} />
              <Link
                to={`/customer/track/${order.id}`}
                className="px-4 py-2 rounded-xl bg-tomato-500 text-white text-xs font-semibold"
              >
                Open Live Map
              </Link>
            </div>
          </div>
          <OrderTimeline status={order.status} />
          <div>
            <h3 className="font-bold text-sm mb-2">Items</h3>
            <div className="space-y-2 text-sm">
              {order.items.map((it) => (
                <div key={it.id} className="flex justify-between">
                  <span>{it.quantity}x {it.name_snapshot}</span>
                  <span>₹{((it.unit_price_cents * it.quantity) / 100).toFixed(2)}</span>
                </div>
              ))}
              <div className="border-t border-slate-100 dark:border-slate-800 pt-2 flex justify-between font-bold">
                <span>Total</span>
                <span>₹{order.total}</span>
              </div>
            </div>
          </div>
        </div>
      ) : (
        <div className="h-32 animate-pulse bg-slate-200 dark:bg-charcoal-800 rounded-2xl" />
      )}
    </CustomerShell>
  );
};

export const CustomerTrack: React.FC = () => {
  const { id } = useParams();
  const { token } = useAuth();
  const [snap, setSnap] = useState<TrackingSnapshot | null>(null);

  useEffect(() => {
    if (!id || !token) return;
    const url = `${API_BASE_URL}/api/orders/${id}/track?token=${encodeURIComponent(token)}`;
    const es = new EventSource(url);

    const onData = (e: MessageEvent) => {
      try {
        setSnap(JSON.parse(e.data));
      } catch {}
    };

    es.addEventListener("snapshot", onData);
    es.addEventListener("update", onData);
    return () => es.close();
  }, [id, token]);

  const markers: MapMarker[] = snap
    ? [
        {
          id: "rest",
          lat: snap.restaurant_lat,
          lng: snap.restaurant_lng,
          label: snap.restaurant_name || "Restaurant",
          color: "#FF6B35",
        },
        {
          id: "dest",
          lat: snap.delivery_lat,
          lng: snap.delivery_lng,
          label: "Customer Destination",
          color: "#10B981",
        },
        ...(snap.rider_lat != null && snap.rider_lng != null
          ? [
              {
                id: "rider",
                lat: snap.rider_lat,
                lng: snap.rider_lng,
                label: `Rider: ${snap.rider_name || "Assigned"}`,
                color: "#E23744",
              },
            ]
          : []),
      ]
    : [];

  return (
    <CustomerShell title="Live Order Tracking (SSE)">
      {!snap ? (
        <div className="h-80 animate-pulse bg-slate-200 dark:bg-charcoal-800 rounded-2xl" />
      ) : (
        <div className="space-y-5">
          <div className="bg-white dark:bg-charcoal-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-5">
            <OrderTimeline status={snap.status} />
          </div>

          <div className="grid lg:grid-cols-3 gap-6">
            <div className="lg:col-span-2 bg-white dark:bg-charcoal-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-4">
              <LeafletMap
                center={[snap.rider_lat ?? snap.restaurant_lat, snap.rider_lng ?? snap.restaurant_lng]}
                markers={markers}
                className="h-96 w-full"
              />
            </div>
            <div className="bg-white dark:bg-charcoal-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-5 space-y-4">
              <div className="flex items-center justify-between">
                <span className="text-xs font-bold uppercase text-slate-500">Current Status</span>
                <StatusBadge status={snap.status} />
              </div>
              <div>
                <p className="text-xs text-slate-500 flex items-center gap-1">
                  <Clock className="w-3.5 h-3.5" /> Estimated Delivery Time
                </p>
                <p className="text-2xl font-bold text-tomato-500">
                  {snap.eta_minutes !== null && snap.eta_minutes !== undefined
                    ? `${snap.eta_minutes} mins`
                    : "Pending"}
                </p>
                <p className="text-[11px] text-slate-400 mt-0.5">{snap.eta_note}</p>
              </div>
              <div className="border-t border-slate-100 dark:border-slate-800 pt-3">
                <p className="text-xs text-slate-500 flex items-center gap-1">
                  <Navigation className="w-3.5 h-3.5" /> Rider Assignment
                </p>
                <p className="font-semibold text-sm mt-0.5">
                  {snap.rider_name ? snap.rider_name : "Searching for nearby rider..."}
                </p>
                {snap.rider_lat != null && snap.rider_lng != null && (
                  <p className="text-xs text-slate-500 mt-1">
                    Live Coords: {snap.rider_lat.toFixed(5)}, {snap.rider_lng.toFixed(5)}
                  </p>
                )}
              </div>
              <div className="text-xs text-slate-400">
                Last SSE update: {new Date(snap.timestamp * 1000).toLocaleTimeString()}
              </div>
            </div>
          </div>
        </div>
      )}
    </CustomerShell>
  );
};

export const CustomerSupport: React.FC = () => (
  <CustomerShell title="AI Customer Support">
    <div className="bg-white dark:bg-charcoal-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-6 max-w-2xl">
      <h2 className="font-bold text-lg mb-2">Grounded AI Order Assistant</h2>
      <p className="text-sm text-slate-500 mb-4">
        Use the floating AI Support widget in the bottom-right corner to ask questions about any of your orders. Every answer is grounded in live database records via tool calling.
      </p>
    </div>
  </CustomerShell>
);

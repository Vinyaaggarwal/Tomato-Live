import React, { useEffect, useState } from "react";
import { Bell, Bike, History, LayoutDashboard, Navigation } from "lucide-react";
import { DashboardLayout, NavItem } from "../../layouts/DashboardLayout";
import { api, extractErrorMessage } from "../../services/api";
import { Order, RiderOffer } from "../../types";
import { useAuth } from "../../context/AuthContext";
import { useToast } from "../../context/ToastContext";
import { LeafletMap } from "../../components/LeafletMap";
import { StatusBadge } from "../../components/StatusBadge";

const RIDER_NAV: NavItem[] = [
  { label: "Dashboard", to: "/rider/dashboard", icon: LayoutDashboard },
  { label: "Offers", to: "/rider/offers", icon: Bell },
  { label: "Active Deliveries", to: "/rider/deliveries", icon: Bike },
  { label: "History", to: "/rider/history", icon: History },
];

export const RiderDashboard: React.FC = () => {
  const { user } = useAuth();
  const { showToast } = useToast();
  const [online, setOnline] = useState(false);
  const [simMove, setSimMove] = useState(false);
  const [lat, setLat] = useState(28.6139);
  const [lng, setLng] = useState(77.209);
  const [offers, setOffers] = useState<RiderOffer[]>([]);
  const [orders, setOrders] = useState<Order[]>([]);

  const riderId = user?.rider_id;

  const sendPing = async (nextLat: number, nextLng: number) => {
    if (!riderId) return;
    try {
      await api.post(`/api/riders/${riderId}/location`, { lat: nextLat, lng: nextLng });
    } catch {}
  };

  useEffect(() => {
    if (!online || !riderId) return;
    sendPing(lat, lng);
    const id = setInterval(() => {
      setLat((prev) => {
        const nextLat = simMove ? Number((prev + (Math.random() - 0.45) * 0.002).toFixed(5)) : prev;
        setLng((prevLng) => {
          const nextLng = simMove ? Number((prevLng + (Math.random() - 0.45) * 0.002).toFixed(5)) : prevLng;
          sendPing(nextLat, nextLng);
          return nextLng;
        });
        return nextLat;
      });
    }, 5000);
    return () => clearInterval(id);
  }, [online, simMove, riderId]);

  const loadData = () => {
    if (!riderId) return;
    api.get<{ offers: RiderOffer[] }>(`/api/riders/${riderId}/offers`).then((r) => setOffers(r.data.offers));
    api.get<Order[]>("/api/orders").then((r) => setOrders(r.data));
  };

  useEffect(() => {
    loadData();
    const id = setInterval(loadData, 4000);
    return () => clearInterval(id);
  }, [riderId]);

  const activeDeliveries = orders.filter((o) => ["READY", "PICKED_UP"].includes(o.status));

  return (
    <DashboardLayout title="Rider Dashboard" navItems={RIDER_NAV}>
      <div className="grid sm:grid-cols-3 gap-4 mb-6">
        <div className="bg-white dark:bg-charcoal-900 p-5 rounded-2xl border border-slate-200 dark:border-slate-800 flex items-center justify-between">
          <div>
            <p className="text-xs text-slate-500 font-semibold uppercase">Status</p>
            <p className={`text-xl font-bold mt-1 ${online ? "text-emerald-500" : "text-slate-400"}`}>
              {online ? "ONLINE (5s Ping)" : "OFFLINE"}
            </p>
          </div>
          <button
            onClick={() => {
              setOnline((v) => !v);
              showToast(!online ? "You are now online" : "You are now offline", "info");
            }}
            className={`px-4 py-2 rounded-xl text-xs font-bold text-white ${
              online ? "bg-slate-600" : "bg-emerald-500"
            }`}
          >
            {online ? "Go Offline" : "Go Online"}
          </button>
        </div>
        <div className="bg-white dark:bg-charcoal-900 p-5 rounded-2xl border border-slate-200 dark:border-slate-800">
          <p className="text-xs text-slate-500 font-semibold uppercase">Pending Offers</p>
          <p className="text-3xl font-bold mt-1 text-tomato-500">{offers.length}</p>
        </div>
        <div className="bg-white dark:bg-charcoal-900 p-5 rounded-2xl border border-slate-200 dark:border-slate-800">
          <p className="text-xs text-slate-500 font-semibold uppercase">Active Deliveries</p>
          <p className="text-3xl font-bold mt-1">{activeDeliveries.length}</p>
        </div>
      </div>

      <div className="bg-white dark:bg-charcoal-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="font-bold flex items-center gap-2">
            <Navigation className="w-4 h-4 text-tomato-500" />
            Your Live Location ({lat}, {lng})
          </h2>
          <label className="flex items-center gap-2 text-xs font-medium cursor-pointer">
            <input
              type="checkbox"
              checked={simMove}
              onChange={(e) => setSimMove(e.target.checked)}
              className="rounded text-tomato-500"
            />
            Simulated Movement Mode (sends real API pings)
          </label>
        </div>
        <LeafletMap
          center={[lat, lng]}
          markers={[{ id: "me", lat, lng, label: "Your Location", color: "#E23744" }]}
          onMapClick={(newLat, newLng) => {
            setLat(Number(newLat.toFixed(5)));
            setLng(Number(newLng.toFixed(5)));
            if (online) sendPing(newLat, newLng);
          }}
        />
      </div>
    </DashboardLayout>
  );
};

export const RiderOffers: React.FC = () => {
  const { user } = useAuth();
  const { showToast } = useToast();
  const [offers, setOffers] = useState<RiderOffer[]>([]);
  const [, setTick] = useState(0);
  const riderId = user?.rider_id;

  const load = () => {
    if (riderId) {
      api.get<{ offers: RiderOffer[] }>(`/api/riders/${riderId}/offers`).then((r) => setOffers(r.data.offers));
    }
  };

  useEffect(() => {
    load();
    const poll = setInterval(load, 3000);
    const timer = setInterval(() => setTick((t) => t + 1), 1000);
    return () => {
      clearInterval(poll);
      clearInterval(timer);
    };
  }, [riderId]);

  const act = async (offerId: string, action: "accept" | "reject") => {
    if (!riderId) return;
    try {
      await api.post(`/api/riders/${riderId}/offers/${offerId}/${action}`);
      showToast(`Offer ${action}ed!`, "success");
      load();
    } catch (err) {
      showToast(extractErrorMessage(err), "error");
    }
  };

  return (
    <DashboardLayout title="Available Delivery Offers" navItems={RIDER_NAV}>
      {offers.length === 0 ? (
        <div className="bg-white dark:bg-charcoal-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-8 text-center text-sm text-slate-500">
          No pending delivery offers right now. Stay online to receive nearby dispatch offers!
        </div>
      ) : (
        <div className="space-y-3">
          {offers.map((off) => {
            const secsLeft = off.expires_at
              ? Math.max(0, Math.floor((new Date(off.expires_at).getTime() - Date.now()) / 1000))
              : 30;
            return (
              <div
                key={off.offer_id}
                className="bg-white dark:bg-charcoal-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-5 flex flex-wrap items-center justify-between gap-4"
              >
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-bold">Order #{off.order_id.slice(0, 8)}</span>
                    <span className="text-xs px-2 py-0.5 rounded-full bg-amber-100 text-amber-800 font-semibold">
                      Expires in {secsLeft}s
                    </span>
                  </div>
                  <p className="text-xs text-slate-500 mt-1">
                    Pickup: {off.restaurant_name || "Restaurant"} → Drop: {off.delivery_address}
                  </p>
                </div>
                <div className="flex gap-2">
                  <button
                    onClick={() => act(off.offer_id, "reject")}
                    className="px-4 py-2 rounded-xl border border-slate-200 dark:border-slate-700 text-xs font-semibold"
                  >
                    Reject
                  </button>
                  <button
                    onClick={() => act(off.offer_id, "accept")}
                    className="px-4 py-2 rounded-xl bg-tomato-500 text-white text-xs font-semibold"
                  >
                    Accept Offer
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </DashboardLayout>
  );
};

export const RiderDeliveries: React.FC = () => {
  const [orders, setOrders] = useState<Order[]>([]);
  const { showToast } = useToast();

  const load = () => {
    api.get<Order[]>("/api/orders").then((r) => setOrders(r.data));
  };
  useEffect(load, []);

  const advance = async (orderId: string, status: "PICKED_UP" | "DELIVERED") => {
    try {
      await api.post(`/api/orders/${orderId}/status`, { status });
      showToast(`Order marked ${status}`, "success");
      load();
    } catch (err) {
      showToast(extractErrorMessage(err), "error");
    }
  };

  const active = orders.filter((o) => ["READY", "PICKED_UP"].includes(o.status));

  return (
    <DashboardLayout title="Active Deliveries" navItems={RIDER_NAV}>
      <div className="space-y-3">
        {active.length === 0 ? (
          <div className="bg-white dark:bg-charcoal-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-8 text-center text-sm text-slate-500">
            No active deliveries assigned.
          </div>
        ) : (
          active.map((o) => (
            <div
              key={o.id}
              className="bg-white dark:bg-charcoal-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-5 flex flex-wrap items-center justify-between gap-4"
            >
              <div>
                <div className="flex items-center gap-2">
                  <span className="font-bold">#{o.id.slice(0, 8)}</span>
                  <StatusBadge status={o.status} />
                </div>
                <p className="text-xs text-slate-500 mt-1">{o.delivery_address} • ₹{o.total}</p>
              </div>
              <div className="flex gap-2">
                {o.status === "READY" && (
                  <button
                    onClick={() => advance(o.id, "PICKED_UP")}
                    className="px-4 py-2 rounded-xl bg-warm-500 text-white text-xs font-semibold"
                  >
                    Confirm Pickup
                  </button>
                )}
                {o.status === "PICKED_UP" && (
                  <button
                    onClick={() => advance(o.id, "DELIVERED")}
                    className="px-4 py-2 rounded-xl bg-emerald-500 text-white text-xs font-semibold"
                  >
                    Complete Delivery
                  </button>
                )}
              </div>
            </div>
          ))
        )}
      </div>
    </DashboardLayout>
  );
};

export const RiderHistory: React.FC = () => {
  const [orders, setOrders] = useState<Order[]>([]);
  useEffect(() => {
    api.get<Order[]>("/api/orders").then((r) => setOrders(r.data));
  }, []);

  const past = orders.filter((o) => ["DELIVERED", "CANCELLED"].includes(o.status));

  return (
    <DashboardLayout title="Delivery History" navItems={RIDER_NAV}>
      <div className="space-y-3">
        {past.map((o) => (
          <div key={o.id} className="bg-white dark:bg-charcoal-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-4 flex justify-between items-center">
            <div>
              <span className="font-bold text-sm">#{o.id.slice(0, 8)}</span>
              <p className="text-xs text-slate-500">{o.delivery_address}</p>
            </div>
            <StatusBadge status={o.status} />
          </div>
        ))}
      </div>
    </DashboardLayout>
  );
};

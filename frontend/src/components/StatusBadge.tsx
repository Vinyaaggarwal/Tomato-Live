import React from "react";
import { OrderStatus } from "../types";

const STATUS_STYLES: Record<OrderStatus, string> = {
  PLACED: "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300",
  ACCEPTED: "bg-blue-100 text-blue-700 dark:bg-blue-950 dark:text-blue-300",
  READY: "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300",
  PICKED_UP: "bg-warm-500/15 text-warm-600 dark:text-warm-500",
  DELIVERED: "bg-emerald-100 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300",
  CANCELLED: "bg-red-100 text-red-700 dark:bg-red-950 dark:text-red-300",
};

export const StatusBadge: React.FC<{ status: OrderStatus }> = ({ status }) => (
  <span
    className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold tracking-wide ${
      STATUS_STYLES[status] || STATUS_STYLES.PLACED
    }`}
  >
    {status.replace("_", " ")}
  </span>
);

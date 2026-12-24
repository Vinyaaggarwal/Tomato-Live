import React from "react";
import { Check, ChefHat, PackageCheck, Bike, Home, XCircle } from "lucide-react";
import { OrderStatus } from "../types";

const STAGES: { key: OrderStatus; label: string; icon: React.FC<{ className?: string }> }[] = [
  { key: "PLACED", label: "Placed", icon: Check },
  { key: "ACCEPTED", label: "Accepted", icon: ChefHat },
  { key: "READY", label: "Ready", icon: PackageCheck },
  { key: "PICKED_UP", label: "Picked Up", icon: Bike },
  { key: "DELIVERED", label: "Delivered", icon: Home },
];

export const OrderTimeline: React.FC<{ status: OrderStatus }> = ({ status }) => {
  if (status === "CANCELLED") {
    return (
      <div className="flex items-center gap-3 p-4 rounded-xl bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-900 text-red-700 dark:text-red-300">
        <XCircle className="w-5 h-5 shrink-0" />
        <span className="font-semibold text-sm">This order was cancelled.</span>
      </div>
    );
  }

  const currentIdx = STAGES.findIndex((s) => s.key === status);

  return (
    <div className="flex items-center justify-between w-full py-2">
      {STAGES.map((stage, idx) => {
        const done = idx <= currentIdx;
        const active = idx === currentIdx;
        const Icon = stage.icon;
        return (
          <React.Fragment key={stage.key}>
            <div className="flex flex-col items-center gap-1.5 z-10">
              <div
                className={`w-9 h-9 rounded-full flex items-center justify-center transition-all ${
                  active
                    ? "bg-tomato-500 text-white ring-4 ring-tomato-500/20"
                    : done
                    ? "bg-emerald-500 text-white"
                    : "bg-slate-200 text-slate-500 dark:bg-charcoal-800 dark:text-slate-400"
                }`}
              >
                <Icon className="w-4 h-4" />
              </div>
              <span
                className={`text-xs font-medium ${
                  done ? "text-charcoal-900 dark:text-white" : "text-slate-400"
                }`}
              >
                {stage.label}
              </span>
            </div>
            {idx < STAGES.length - 1 && (
              <div
                className={`flex-1 h-1 mx-1 rounded-full -mt-5 ${
                  idx < currentIdx ? "bg-emerald-500" : "bg-slate-200 dark:bg-charcoal-800"
                }`}
              />
            )}
          </React.Fragment>
        );
      })}
    </div>
  );
};

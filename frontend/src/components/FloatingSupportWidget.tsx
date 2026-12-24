import React, { useEffect, useState } from "react";
import { MessageSquare, Send, X, Bot } from "lucide-react";
import { api, extractErrorMessage } from "../services/api";
import { Order } from "../types";

interface Message {
  role: "user" | "assistant";
  text: string;
  meta?: string;
}

export const FloatingSupportWidget: React.FC<{ defaultOrderId?: string }> = ({
  defaultOrderId,
}) => {
  const [open, setOpen] = useState(false);
  const [orders, setOrders] = useState<Order[]>([]);
  const [orderId, setOrderId] = useState(defaultOrderId || "");
  const [question, setQuestion] = useState("");
  const [loading, setLoading] = useState(false);
  const [messages, setMessages] = useState<Message[]>([
    {
      role: "assistant",
      text: "Hi! Ask me about any of your orders (status, ETA, rider, or delay reason).",
    },
  ]);

  useEffect(() => {
    if (defaultOrderId) setOrderId(defaultOrderId);
  }, [defaultOrderId]);

  useEffect(() => {
    if (open && orders.length === 0) {
      api.get<Order[]>("/api/orders").then((res) => {
        setOrders(res.data);
        if (!orderId && res.data.length > 0) setOrderId(res.data[0].id);
      }).catch(() => {});
    }
  }, [open]);

  const send = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!question.trim() || !orderId) return;
    const q = question.trim();
    setMessages((prev) => [...prev, { role: "user", text: q }]);
    setQuestion("");
    setLoading(true);
    try {
      const res = await api.post<{ answer: string; delay_reason: string; tools_called: string[] }>(
        "/api/support/ask",
        { order_id: orderId, question: q }
      );
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          text: res.data.answer,
          meta: `Delay: ${res.data.delay_reason} • Tools: ${res.data.tools_called.join(", ")}`,
        },
      ]);
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        { role: "assistant", text: `Error: ${extractErrorMessage(err)}` },
      ]);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed bottom-5 right-5 z-40">
      {!open ? (
        <button
          onClick={() => setOpen(true)}
          className="flex items-center gap-2 bg-tomato-500 hover:bg-tomato-600 text-white px-4 py-3 rounded-full shadow-xl font-medium text-sm transition-transform hover:scale-105"
        >
          <MessageSquare className="w-4 h-4" />
          AI Support
        </button>
      ) : (
        <div className="w-80 sm:w-96 bg-white dark:bg-charcoal-900 border border-slate-200 dark:border-slate-800 rounded-2xl shadow-2xl flex flex-col overflow-hidden">
          <div className="bg-tomato-500 text-white px-4 py-3 flex items-center justify-between">
            <div className="flex items-center gap-2 font-semibold text-sm">
              <Bot className="w-4 h-4" />
              Tomato Live AI Support
            </div>
            <button onClick={() => setOpen(false)}>
              <X className="w-4 h-4" />
            </button>
          </div>
          <div className="p-3 border-b border-slate-100 dark:border-slate-800">
            <select
              value={orderId}
              onChange={(e) => setOrderId(e.target.value)}
              className="w-full text-xs rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-charcoal-800 px-2.5 py-2"
            >
              <option value="">Select an order...</option>
              {orders.map((o) => (
                <option key={o.id} value={o.id}>
                  #{o.id.slice(0, 8)} — {o.status} (₹{o.total})
                </option>
              ))}
            </select>
          </div>
          <div className="h-64 overflow-y-auto p-3 space-y-2.5 text-sm">
            {messages.map((m, i) => (
              <div
                key={i}
                className={`p-2.5 rounded-xl max-w-[90%] ${
                  m.role === "user"
                    ? "ml-auto bg-tomato-500 text-white"
                    : "bg-slate-100 dark:bg-charcoal-800 text-charcoal-900 dark:text-slate-100"
                }`}
              >
                <p>{m.text}</p>
                {m.meta && <p className="text-[10px] opacity-70 mt-1">{m.meta}</p>}
              </div>
            ))}
            {loading && <p className="text-xs text-slate-400">Checking order records...</p>}
          </div>
          <form onSubmit={send} className="p-2.5 border-t border-slate-100 dark:border-slate-800 flex gap-2">
            <input
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="Where is my order?"
              className="flex-1 text-sm rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-charcoal-800 px-3 py-1.5"
            />
            <button
              type="submit"
              disabled={loading || !orderId}
              className="bg-tomato-500 hover:bg-tomato-600 disabled:opacity-50 text-white p-2 rounded-lg"
            >
              <Send className="w-4 h-4" />
            </button>
          </form>
        </div>
      )}
    </div>
  );
};

import React, { createContext, useContext, useState } from "react";
import { CartItem, MenuItem, Restaurant } from "../types";

interface CartContextValue {
  items: CartItem[];
  restaurant: Restaurant | null;
  addItem: (item: MenuItem, restaurant: Restaurant) => void;
  updateQuantity: (menuItemId: string, quantity: number) => void;
  clearCart: () => void;
  totalCents: number;
  totalCount: number;
}

const CartContext = createContext<CartContextValue | undefined>(undefined);

export const CartProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [items, setItems] = useState<CartItem[]>([]);

  const restaurant = items.length > 0 ? items[0].restaurant : null;

  const addItem = (menuItem: MenuItem, rest: Restaurant) => {
    setItems((prev) => {
      if (prev.length > 0 && prev[0].restaurant.id !== rest.id) {
        return [{ menuItem, restaurant: rest, quantity: 1 }];
      }
      const idx = prev.findIndex((i) => i.menuItem.id === menuItem.id);
      if (idx >= 0) {
        const copy = [...prev];
        copy[idx] = { ...copy[idx], quantity: copy[idx].quantity + 1 };
        return copy;
      }
      return [...prev, { menuItem, restaurant: rest, quantity: 1 }];
    });
  };

  const updateQuantity = (menuItemId: string, quantity: number) => {
    setItems((prev) =>
      quantity <= 0
        ? prev.filter((i) => i.menuItem.id !== menuItemId)
        : prev.map((i) => (i.menuItem.id === menuItemId ? { ...i, quantity } : i))
    );
  };

  const clearCart = () => setItems([]);

  const totalCents = items.reduce((sum, i) => sum + i.menuItem.price_cents * i.quantity, 0);
  const totalCount = items.reduce((sum, i) => sum + i.quantity, 0);

  return (
    <CartContext.Provider
      value={{ items, restaurant, addItem, updateQuantity, clearCart, totalCents, totalCount }}
    >
      {children}
    </CartContext.Provider>
  );
};

export function useCart(): CartContextValue {
  const ctx = useContext(CartContext);
  if (!ctx) throw new Error("useCart must be used within CartProvider");
  return ctx;
}

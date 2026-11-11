import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

interface Focus { symbol: string | null; setSymbol: (s: string | null) => void }
const Ctx = createContext<Focus>({ symbol: null, setSymbol: () => {} });

/** Lets the always-on chat know which stock you are looking at. */
export function ChatFocusProvider({ children }: { children: (symbol: string | null) => ReactNode }) {
  const [symbol, setSymbol] = useState<string | null>(null);
  return <Ctx.Provider value={{ symbol, setSymbol }}>{children(symbol)}</Ctx.Provider>;
}

/** Call from a panel that shows one stock. The chat then answers about it until the panel closes. */
export function useChatFocus(symbol: string | null) {
  const { setSymbol } = useContext(Ctx);
  useEffect(() => {
    if (!symbol) return;
    setSymbol(symbol);
    return () => setSymbol(null);
  }, [symbol, setSymbol]);
}

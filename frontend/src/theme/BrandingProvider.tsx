import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import {
  applyTenantBrandingVars,
  DEFAULT_BRANDING,
  type TenantBrandingTheme,
} from "./branding";

interface TenantBrandingContextValue {
  branding: TenantBrandingTheme;
  setBranding: (next: TenantBrandingTheme) => void;
  resetBranding: () => void;
}

const TenantBrandingContext = createContext<TenantBrandingContextValue | null>(null);

export function TenantBrandingProvider({ children }: { children: ReactNode }) {
  const [branding, setBrandingState] = useState<TenantBrandingTheme>(DEFAULT_BRANDING);

  useEffect(() => {
    applyTenantBrandingVars(branding);
  }, [branding]);

  const setBranding = useCallback((next: TenantBrandingTheme) => {
    applyTenantBrandingVars(next);
    setBrandingState(next);
  }, []);

  const resetBranding = useCallback(() => {
    applyTenantBrandingVars(DEFAULT_BRANDING);
    setBrandingState(DEFAULT_BRANDING);
  }, []);

  const value = useMemo(
    () => ({ branding, setBranding, resetBranding }),
    [branding, setBranding, resetBranding],
  );

  return <TenantBrandingContext.Provider value={value}>{children}</TenantBrandingContext.Provider>;
}

export function useTenantBranding(): TenantBrandingContextValue {
  const ctx = useContext(TenantBrandingContext);
  if (!ctx) {
    throw new Error("useTenantBranding must be used within TenantBrandingProvider");
  }
  return ctx;
}

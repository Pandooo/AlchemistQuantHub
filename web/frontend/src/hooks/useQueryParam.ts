import { useSearchParams, useNavigate, useLocation } from "react-router-dom";
import { useCallback } from "react";

export function useQueryParam(key: string, defaultValue = ""): [string, (v: string) => void] {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const { pathname } = useLocation();

  const value = searchParams.get(key) ?? defaultValue;

  const setValue = useCallback(
    (v: string) => {
      const params = new URLSearchParams(searchParams.toString());
      if (v === defaultValue || v === "") {
        params.delete(key);
      } else {
        params.set(key, v);
      }
      const qs = params.toString();
      navigate(pathname + (qs ? `?${qs}` : ""), { replace: true });
    },
    [key, defaultValue, searchParams, navigate, pathname]
  );

  return [value, setValue];
}

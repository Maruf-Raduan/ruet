"use client";

import { Button } from "@/components/ui/button";
import { THEME_KEY } from "@/lib/theme";

export function ThemeToggle() {
  function toggle() {
    const dark = document.documentElement.classList.toggle("dark");
    localStorage.setItem(THEME_KEY, dark ? "dark" : "light");
  }
  return (
    <Button variant="ghost" size="sm" className="w-full justify-start px-2 hover:bg-sidebar-accent hover:text-white" onClick={toggle}>
      Day or night colours
    </Button>
  );
}

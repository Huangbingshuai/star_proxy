"use client";

import { useRef, type ReactNode } from "react";
import { useDialogFocus } from "./use-dialog-focus";

export default function DialogBackdrop({ children, className = "" }: { children: ReactNode; className?: string }) {
  const backdropRef = useRef<HTMLDivElement>(null);
  useDialogFocus(true, backdropRef);
  return <div ref={backdropRef} tabIndex={-1} className={`modalBackdrop ${className}`.trim()}>{children}</div>;
}

import React from "react";
import { AlertTriangle, CheckCircle2, Info, ShieldCheck, XCircle } from "lucide-react";

export const theme = {
  bgPrimary: "#FFFFFF",
  bgSecondary: "#F5F7FA",
  accent: "#2563EB",
  textPrimary: "#0F172A",
  textSecondary: "#64748B",
  border: "#E2E8F0",
} as const;

export function BrandLogo({ subtitle = "OT RECOVERY ASSURANCE" }: { subtitle?: string }) {
  return (
    <div className="flex items-center gap-2.5">
      <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-[#2563EB] text-white shadow-sm">
        <ShieldCheck className="h-5 w-5" />
      </div>
      <div className="leading-tight">
        <div className="flex items-center gap-1.5 text-sm font-bold tracking-tight text-[#0F172A]">
          <span>ReSure-OT</span>
          <span className="rounded bg-[#EFF6FF] px-1.5 py-0.5 text-[10px] font-semibold text-[#2563EB]">
            LAB
          </span>
        </div>
        <div className="text-[10px] font-semibold tracking-wider text-[#64748B] uppercase">
          {subtitle}
        </div>
      </div>
    </div>
  );
}

export function LabBoundaryBanner({
  text = "Controlled benchmark laboratory — not connected to a production grid.",
}: {
  text?: string;
}) {
  return (
    <div className="border-b border-[#E2E8F0] bg-[#FFFFFF] px-4 py-2 text-center text-xs font-medium text-[#64748B]">
      {text}
    </div>
  );
}

export function SurfaceCard({
  children,
  className = "",
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      className={`rounded-xl border border-[#E2E8F0] bg-[#FFFFFF] shadow-[0_1px_3px_rgba(15,23,42,0.05)] ${className}`}
    >
      {children}
    </div>
  );
}

export type BadgeTone = "success" | "warning" | "danger" | "info" | "neutral";

export function toneFromDecision(val?: string | null): BadgeTone {
  const v = (val || "").toUpperCase();
  if (v === "RECOMMENDED" || v === "PASS_DEFINED_CHECKS" || v === "APPROVED" || v === "ACTIVE" || v === "COMPLETE") {
    return "success";
  }
  if (v === "REJECTED" || v === "REJECT" || v === "FAILED" || v === "DECLINED") {
    return "danger";
  }
  if (v === "INCONCLUSIVE" || v === "PENDING" || v === "PENDING_REVIEW" || v === "REVIEW_REQUIRED") {
    return "warning";
  }
  return "neutral";
}

export function StatusBadge({
  tone,
  label,
  showIcon = true,
}: {
  tone: BadgeTone;
  label: string;
  showIcon?: boolean;
}) {
  const styles: Record<BadgeTone, string> = {
    success: "border-[#A7F3D0] bg-[#ECFDF5] text-[#047857]",
    warning: "border-[#FDE68A] bg-[#FFFBEB] text-[#B45309]",
    danger: "border-[#FECACA] bg-[#FEF2F2] text-[#B91C1C]",
    info: "border-[#BFDBFE] bg-[#EFF6FF] text-[#1D4ED8]",
    neutral: "border-[#E2E8F0] bg-[#F8FAFC] text-[#475569]",
  };
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-semibold ${styles[tone]}`}
    >
      {showIcon && tone === "success" && <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />}
      {showIcon && tone === "warning" && <AlertTriangle className="h-3.5 w-3.5 shrink-0" />}
      {showIcon && tone === "danger" && <XCircle className="h-3.5 w-3.5 shrink-0" />}
      {showIcon && tone === "info" && <Info className="h-3.5 w-3.5 shrink-0" />}
      <span>{label}</span>
    </span>
  );
}

export function AlertBanner({
  tone,
  children,
}: {
  tone: "error" | "success" | "warning" | "info";
  children: React.ReactNode;
}) {
  const styles = {
    error: "border-[#FECACA] bg-[#FEF2F2] text-[#B91C1C]",
    success: "border-[#A7F3D0] bg-[#ECFDF5] text-[#047857]",
    warning: "border-[#FDE68A] bg-[#FFFBEB] text-[#B45309]",
    info: "border-[#BFDBFE] bg-[#EFF6FF] text-[#1D4ED8]",
  };
  return (
    <div className={`rounded-lg border px-3.5 py-2.5 text-xs font-medium ${styles[tone]}`}>
      {children}
    </div>
  );
}

export function EmptyState({
  icon,
  title,
  description,
}: {
  icon: React.ReactNode;
  title: string;
  description: string;
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-lg border border-dashed border-[#E2E8F0] bg-[#F8FAFC] px-6 py-10 text-center">
      <div className="mb-2.5 flex h-10 w-10 items-center justify-center rounded-full bg-[#FFFFFF] text-[#64748B] shadow-xs border border-[#E2E8F0]">
        {icon}
      </div>
      <div className="text-sm font-semibold text-[#0F172A]">{title}</div>
      <p className="mt-1 max-w-md text-xs text-[#64748B]">{description}</p>
    </div>
  );
}

export function LoadingSkeleton({ rows = 3 }: { rows?: number }) {
  return (
    <div className="space-y-4 animate-pulse">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
        {Array.from({ length: 5 }).map((_, i) => (
          <div key={i} className="h-24 rounded-xl border border-[#E2E8F0] bg-[#FFFFFF] p-4">
            <div className="h-3 w-24 rounded bg-[#E2E8F0]" />
            <div className="mt-3 h-7 w-14 rounded bg-[#E2E8F0]" />
          </div>
        ))}
      </div>
      <div className="rounded-xl border border-[#E2E8F0] bg-[#FFFFFF] p-5 space-y-3">
        {Array.from({ length: rows }).map((_, i) => (
          <div key={i} className="h-12 rounded-lg bg-[#F5F7FA]" />
        ))}
      </div>
    </div>
  );
}

export const inputClass =
  "w-full rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] px-3 py-2 text-sm text-[#0F172A] placeholder:text-[#94A3B8] focus:border-[#2563EB] focus:outline-none focus:ring-2 focus:ring-[#2563EB]/15";

export const selectClass =
  "w-full rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] px-3 py-2 text-xs font-medium text-[#0F172A] focus:border-[#2563EB] focus:outline-none focus:ring-2 focus:ring-[#2563EB]/15";

export const btnPrimaryClass =
  "inline-flex items-center justify-center gap-1.5 rounded-lg bg-[#2563EB] px-4 py-2 text-xs font-semibold text-white shadow-xs transition hover:bg-[#1D4ED8] disabled:cursor-not-allowed disabled:opacity-50";

export const btnSecondaryClass =
  "inline-flex items-center justify-center gap-1.5 rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] px-3 py-1.5 text-xs font-semibold text-[#0F172A] shadow-2xs transition hover:bg-[#F5F7FA] disabled:cursor-not-allowed disabled:opacity-50";

export const btnDangerClass =
  "inline-flex items-center justify-center gap-1.5 rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-3 py-1.5 text-xs font-semibold text-[#B91C1C] transition hover:bg-[#FEE2E2] disabled:cursor-not-allowed disabled:opacity-50";

"use client";
import * as React from "react";
import * as TabsPrimitive from "@radix-ui/react-tabs";
import { cn } from "@/lib/utils";

export const Tabs = TabsPrimitive.Root;
export function TabsList({ className, ...p }: React.ComponentProps<typeof TabsPrimitive.List>) {
  return <TabsPrimitive.List className={cn("flex gap-1 border-b border-rule", className)} {...p} />;
}
export function TabsTrigger({ className, ...p }: React.ComponentProps<typeof TabsPrimitive.Trigger>) {
  return <TabsPrimitive.Trigger className={cn(
    "-mb-px border-b-2 border-transparent px-3 py-2 text-sm font-semibold text-ink-2 data-[state=active]:border-action " +
    "data-[state=active]:text-ink", className)} {...p} />;
}
export const TabsContent = (p: React.ComponentProps<typeof TabsPrimitive.Content>) => <TabsPrimitive.Content className="pt-4" {...p} />;

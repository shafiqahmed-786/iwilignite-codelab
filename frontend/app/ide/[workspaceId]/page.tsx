"use client";
import { Suspense, use } from "react";
import { useSearchParams } from "next/navigation";
import IdeWorkspace from "@/components/IdeWorkspace";
import { RequireAuth } from "@/components/AuthShell";

function IdeRoute({ workspaceId }: { workspaceId: string }) {
  const params = useSearchParams();
  return (
    <RequireAuth>
      <IdeWorkspace workspaceId={workspaceId} taskId={params.get("task") ?? undefined} />
    </RequireAuth>
  );
}

export default function IdePage({
  params,
}: {
  params: Promise<{ workspaceId: string }>;
}) {
  const { workspaceId } = use(params);
  return (
    <Suspense>
      <IdeRoute workspaceId={decodeURIComponent(workspaceId)} />
    </Suspense>
  );
}

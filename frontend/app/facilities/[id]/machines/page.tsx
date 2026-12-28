"use client";

import { useParams } from "next/navigation";
import { MachinesView } from "@/features/okw/MachinesView";

export default function Page() {
  const { id } = useParams<{ id: string }>();
  return <MachinesView id={id} />;
}

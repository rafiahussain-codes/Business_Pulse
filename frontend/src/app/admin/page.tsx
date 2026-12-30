import type { Metadata } from "next";
import { AdminPage } from "@/components/admin/admin-page";

export const metadata: Metadata = { title: "Admin | Selnum" };

export default function Page() {
  return <AdminPage />;
}

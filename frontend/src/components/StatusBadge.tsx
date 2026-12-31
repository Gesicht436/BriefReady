import type { Status } from "../../../contracts/types";

interface StatusBadgeProps {
  status: Status;
}

export default function StatusBadge({ status }: StatusBadgeProps) {
  const label = status[0].toUpperCase() + status.slice(1);
  return <span className={`status-badge status-${status}`}>{label}</span>;
}
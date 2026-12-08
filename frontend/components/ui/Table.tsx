import type { ReactNode } from "react";
import { cx } from "./cx";
import { LoadingState } from "./States";

export type Column<T> = {
  key: string;
  header: ReactNode;
  render?: (row: T) => ReactNode;
  width?: string;
};

export type TableProps<T> = {
  columns: Array<Column<T>>;
  rows: Array<T>;
  rowKey: (row: T) => string;
  empty?: ReactNode;
  loading?: boolean;
  className?: string;
};

/** Standard data table: consistent header/rows/hover/empty/loading. */
export default function Table<T>({
  columns,
  rows,
  rowKey,
  empty,
  loading = false,
  className,
}: TableProps<T>) {
  return (
    <div className={cx("ds-table-wrap", className)}>
      <table className="ds-table">
        <thead>
          <tr>
            {columns.map((col) => (
              <th key={col.key} style={col.width ? { width: col.width } : undefined}>
                {col.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={rowKey(row)}>
              {columns.map((col) => (
                <td key={col.key}>{col.render ? col.render(row) : String((row as Record<string, unknown>)[col.key] ?? "")}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {loading ? <LoadingState /> : null}
      {!loading && rows.length === 0 && empty ? <div className="ds-empty">{empty}</div> : null}
    </div>
  );
}

export type TableKind = "admin" | "users" | "admin-wrap" | "users-wrap";

const TABLE_CLASS: Record<TableKind, string> = {
  admin: "admin-table",
  users: "admin-users-table",
  "admin-wrap": "admin-table-wrap",
  "users-wrap": "admin-users-table-wrap",
};

/** Canonical table-family class map (BUG-UI-07): one source of truth for the legacy table shells. */
export function tableClass(
  kind: TableKind = "admin",
  ...extras: Array<string | false | null | undefined>
): string {
  return cx(TABLE_CLASS[kind], ...extras);
}

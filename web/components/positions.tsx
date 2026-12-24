import { Cell, Row, Table } from "@/components/ui";
import { day, decimal, money } from "@/lib/format";
import type { Position } from "@/lib/types";

export function PositionTable({ rows, showInvestor, action }: { rows: Position[]; showInvestor?: boolean; action?: (p: Position) => React.ReactNode }) {
  const right = (label: string) => ({ label, right: true });
  return (
    <Table label="Positions" head={[...(showInvestor ? ["Investor"] : []), "Fund", right("Committed"), right("Funded"), right("Unfunded"), right("Distributed"), right("Units"), right("Value"), ...(action ? [""] : [])]}>
      {rows.map((p) => (
        <Row key={p.id}>
          {showInvestor && <Cell>{p.investor_name}<span className="num block text-muted">{p.investor_account}</span></Cell>}
          <Cell>{p.fund_name}<span className="block text-muted">${decimal(p.nav_per_unit)} on {day(p.nav_date)}</span></Cell>
          <Cell right>{money(p.committed)}</Cell>
          <Cell right>{money(p.funded)}</Cell>
          <Cell right>{money(p.unfunded)}</Cell>
          <Cell right>{money(p.distributed)}</Cell>
          <Cell right>{decimal(p.units)}</Cell>
          <Cell right className="font-semibold">{money(p.current_value)}</Cell>
          {action && <Cell right>{action(p)}</Cell>}
        </Row>
      ))}
    </Table>
  );
}

// Component tests (Vitest + Testing Library), run in CI with the real packages: `npm test`.
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { StateBadge, ValidationBadge } from "@/components/report-bits";
import { Stat } from "@/components/ui/field";
import { Button } from "@/components/ui/button";

describe("labels never overstate validation", () => {
  it("shows not performed unless UAAS really validated the version", () => {
    render(<ValidationBadge performed={false} />);
    expect(screen.getByText("Independent validation: not performed")).toBeInTheDocument();
    expect(screen.queryByText(/validated by UAAS/i)).toBeNull();
  });
  it("names the standalone states plainly", () => {
    render(<><StateBadge state="STANDALONE_APPROVED" /><StateBadge state="STANDALONE_REVIEW" /></>);
    expect(screen.getByText("Human-reviewed, not independently validated")).toBeInTheDocument();
    expect(screen.getByText("Awaiting human review (not validated)")).toBeInTheDocument();
  });
});

describe("ui primitives", () => {
  it("renders a stat with tabular figures", () => {
    render(<Stat label="Report versions" value={12} />);
    expect(screen.getByText("12")).toHaveClass("figure");
  });
  it("disables buttons", () => {
    render(<Button disabled>Approve</Button>);
    expect(screen.getByRole("button", { name: "Approve" })).toBeDisabled();
  });
});

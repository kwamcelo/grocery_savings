import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

function Greeting({ name }: { name: string }) {
  return <h1>Hello, {name}</h1>;
}

describe("test harness", () => {
  it("renders a React component into jsdom", () => {
    render(<Greeting name="shopper" />);
    expect(screen.getByRole("heading", { name: "Hello, shopper" })).toBeInTheDocument();
  });
});

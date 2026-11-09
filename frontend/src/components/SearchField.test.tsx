import { fireEvent, render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { SearchField } from "./SearchField";

test("typing reports the text and the clear button empties it", () => {
  const onValue = vi.fn();
  const { rerender } = render(<SearchField label="Search lessons" value="" onValue={onValue} />);
  expect(screen.queryByRole("button", { name: /clear/i })).toBeNull();
  fireEvent.change(screen.getByLabelText("Search lessons"), { target: { value: "rsi" } });
  expect(onValue).toHaveBeenCalledWith("rsi");
  rerender(<SearchField label="Search lessons" value="rsi" onValue={onValue} />);
  fireEvent.click(screen.getByRole("button", { name: "Clear search lessons" }));
  expect(onValue).toHaveBeenLastCalledWith("");
});

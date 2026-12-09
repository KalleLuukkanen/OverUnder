// the who's-out toggle: what a tap on a chip asks the model for
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import WhosOut from "./WhosOut";
import { mate } from "../../../test/legs";

// Edwards' teammates: Gobert playing, Randle out (missed the latest game), DiVincenzo out for long
const TEAMMATES = [
    mate(1, "Rudy Gobert"),
    mate(2, "Julius Randle", { out: true, out_default: true }),
    mate(3, "Donte DiVincenzo", { long_out: true, games_out: 14 }),
];

const setup = (props: Partial<Parameters<typeof WhosOut>[0]> = {}) => {
    const onChange = vi.fn();
    render(<WhosOut teammates={TEAMMATES} custom={false} canMarkBack refreshing={false} onChange={onChange} {...props} />);
    return { onChange, user: userEvent.setup() };
};

const chip = (name: RegExp) => screen.getByRole("button", { name });

describe("WhosOut", () => {
    it("shows the model's guess: who's out, who's playing, who's out for long", () => {
        setup();
        expect(screen.getByText(/The model's guess/)).toBeInTheDocument();
        expect(chip(/Rudy Gobert/)).toHaveAttribute("aria-pressed", "false");
        expect(chip(/Julius Randle/)).toHaveAttribute("aria-pressed", "true");
        expect(chip(/Donte DiVincenzo/)).toHaveTextContent("out 14 games");
    });

    it("marks a playing teammate out, keeping the others as they are", async () => {
        const { onChange, user } = setup();
        await user.click(chip(/Rudy Gobert/));
        expect(onChange).toHaveBeenCalledWith({ out: [2, 1], back: [] });
    });

    it("puts an out teammate back in", async () => {
        const { onChange, user } = setup();
        await user.click(chip(/Julius Randle/));
        expect(onChange).toHaveBeenCalledWith({ out: [], back: [] });
    });

    it("marks a long-term absentee back, when the model knows about returns", async () => {
        const { onChange, user } = setup();
        await user.click(chip(/Donte DiVincenzo/));
        expect(onChange).toHaveBeenCalledWith({ out: [2], back: [3] });
    });

    it("can't mark anyone back when the model doesn't know about returns", () => {
        setup({ canMarkBack: false });
        expect(screen.queryByRole("button", { name: /Donte DiVincenzo/ })).not.toBeInTheDocument();
        expect(screen.getByText("Donte DiVincenzo")).toBeInTheDocument();
    });

    it("resets a custom pick to the model's guess", async () => {
        const { onChange, user } = setup({ custom: true });
        expect(screen.getByText(/Your pick/)).toBeInTheDocument();
        await user.click(screen.getByRole("button", { name: "Reset" }));
        expect(onChange).toHaveBeenCalledWith(null);
    });

    it("can't be tapped while the new chance is loading", () => {
        setup({ refreshing: true });
        expect(chip(/Rudy Gobert/)).toBeDisabled();
    });

    it("shows nothing without teammates", () => {
        const { container } = render(<WhosOut teammates={[]} custom={false} canMarkBack refreshing={false} onChange={vi.fn()} />);
        expect(container).toBeEmptyDOMElement();
    });
});

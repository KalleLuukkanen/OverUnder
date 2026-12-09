// saving a checked bet: as a single, or into one of the member's open parlays (the api mocked)
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import AddToParlay from "./AddToParlay";
import { addLeg, createParlay, createSingle, getParlays, type NewLeg } from "../../api/parlaysApi";
import { ApiError } from "../../api/apiClient";
import { parlay, playerLeg } from "../../test/legs";

// signed in unless a test says otherwise
const session = vi.hoisted(() => ({ current: { user: { id: "u1" } } as object | null }));
vi.mock("../../utils/auth", () => ({
    authClient: { useSession: () => ({ data: session.current, isPending: false }) },
}));
vi.mock("../../api/parlaysApi", () => ({
    getParlays: vi.fn(),
    createParlay: vi.fn(),
    createSingle: vi.fn(),
    addLeg: vi.fn(),
}));

const LEG: NewLeg = { player_id: 1641705, stat: "pts", line: 28.5, side: "over", odds: 1.87 };

const setup = async () => {
    render(<MemoryRouter><AddToParlay leg={LEG} /></MemoryRouter>);
    const user = userEvent.setup();
    // the open parlays are loaded first
    await screen.findByRole("option", { name: /New parlay/ });
    return user;
};

describe("AddToParlay", () => {
    beforeEach(() => {
        vi.clearAllMocks();
        session.current = { user: { id: "u1" } };
        vi.mocked(getParlays).mockResolvedValue([
            parlay({ id: 7, name: "Friday", legs: [playerLeg()] }),
            parlay({ id: 8, kind: "single", name: "Single", legs: [playerLeg()] }),
            parlay({ id: 9, name: "Last week", status: "won", legs: [playerLeg()] }),
        ]);
    });

    it("offers only the open parlays, not singles or settled ones", async () => {
        await setup();
        const options = screen.getAllByRole("option").map((o) => o.textContent);
        expect(options).toEqual(["Friday (1 leg)", "New parlay..."]);
        expect(screen.getByRole("combobox", { name: "Parlay" })).toHaveValue("7");
    });

    it("saves the bet as a single", async () => {
        vi.mocked(createSingle).mockResolvedValue({ id: 10 });
        const user = await setup();
        await user.click(screen.getByRole("button", { name: /Save as single/ }));
        expect(createSingle).toHaveBeenCalledWith(LEG);
        expect(await screen.findByText(/Saved as a single bet/)).toBeInTheDocument();
        expect(addLeg).not.toHaveBeenCalled();
    });

    it("adds the bet to the chosen parlay", async () => {
        vi.mocked(addLeg).mockResolvedValue({ id: 40 });
        const user = await setup();
        await user.click(screen.getByRole("button", { name: /Add to parlay/ }));
        expect(addLeg).toHaveBeenCalledWith(7, LEG);
        expect(await screen.findByText(/Added to Friday/)).toBeInTheDocument();
    });

    it("creates a new parlay with the given name first", async () => {
        vi.mocked(createParlay).mockResolvedValue({ id: 11 });
        vi.mocked(addLeg).mockResolvedValue({ id: 41 });
        const user = await setup();
        await user.selectOptions(screen.getByRole("combobox", { name: "Parlay" }), "new");
        await user.clear(screen.getByRole("textbox", { name: "New parlay name" }));
        await user.type(screen.getByRole("textbox", { name: "New parlay name" }), "Sunday");
        await user.click(screen.getByRole("button", { name: /Add to parlay/ }));
        expect(createParlay).toHaveBeenCalledWith("Sunday");
        expect(addLeg).toHaveBeenCalledWith(11, LEG);
        expect(await screen.findByText(/Added to Sunday/)).toBeInTheDocument();
    });

    it("shows the server's reason when the bet can't be saved", async () => {
        vi.mocked(createSingle).mockRejectedValue(new ApiError(400, "This player has no upcoming game to bet on"));
        const user = await setup();
        await user.click(screen.getByRole("button", { name: /Save as single/ }));
        expect(await screen.findByText("This player has no upcoming game to bet on")).toBeInTheDocument();
    });

    it("asks a signed out user to sign in", () => {
        session.current = null;
        render(<MemoryRouter><AddToParlay leg={LEG} /></MemoryRouter>);
        expect(screen.getByRole("link", { name: "Sign in" })).toBeInTheDocument();
        expect(screen.queryByRole("button", { name: /Save as single/ })).not.toBeInTheDocument();
    });
});

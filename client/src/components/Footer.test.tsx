import { render, screen } from "@testing-library/react";
import Footer from "./Footer";

// the disclaimer has to be there on every page: the age limit, "not betting advice" and where to get help
describe("Footer", () => {
    it("shows the age limit, that it isn't betting advice, and a link to gambling help", () => {
        render(<Footer />);
        expect(screen.getByText("18+")).toBeInTheDocument();
        expect(screen.getByText(/not betting advice/)).toBeInTheDocument();
        // opens in a new tab without giving the other site access to this one
        const help = screen.getByRole("link", { name: "Peluuri" });
        expect(help).toHaveAttribute("href", "https://www.peluuri.fi/en");
        expect(help).toHaveAttribute("rel", "noopener noreferrer");
    });
});

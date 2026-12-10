// on every page under the content: what the site is (and isn't), the age limit, where to get help,
// and where the data comes from
// zinc classes like the rest of the app, so the light theme recolours it too (index.css)
function Footer() {
    return (
        <footer className="border-t border-zinc-800">
            <div className="max-w-7xl mx-auto px-4 py-6 space-y-2 text-xs text-zinc-500">
                <p>
                    <span className="inline-block mr-2 px-1.5 py-0.5 rounded border border-zinc-700 font-semibold text-zinc-300">18+</span>
                    OverUnder is for information and entertainment only. The hit rates and model chances are estimates
                    from past games, not betting advice, and no estimate guarantees a result. Only bet what you can afford
                    to lose. If gambling is causing you problems, help is available
                    at <a className="text-sky-400 hover:underline" href="https://www.peluuri.fi/en" target="_blank" rel="noopener noreferrer">Peluuri</a>.
                </p>
                <p>
                    OverUnder doesn't take bets or link to bookmakers. Not affiliated with the NBA. Stats from
                    the public <a className="text-sky-400 hover:underline" href="https://www.kaggle.com/datasets/eoinamoore/historical-nba-data-and-player-box-scores" target="_blank" rel="noopener noreferrer">historical NBA data</a> dataset
                    on Kaggle, updated daily.
                </p>
            </div>
        </footer>
    )
}

export default Footer;

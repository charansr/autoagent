import { buttonClass } from "@autoagent/shared/ui/base";
import { ScoreCard } from "@autoagent/shared/ui/ScoreCard";
import { Link } from "react-router-dom";
import { Wordmark } from "../Shell";
import { EXAMPLE } from "./example";

const STEPS = [
  ["Open a listing", "Browse Craigslist or Cars.com as usual. The AutoAgent panel appears beside the car."],
  ["Read the sticker", "Price score, risk score and what the car costs you each month, with the lines that make it up."],
  ["Ask, save, message", "Question the copilot, save the car to compare later, and get a message to the seller to send yourself."],
] as const;

const SOURCES = [
  ["Deal score", "The asking price against similar cars of the same model, plus mileage and how long it has been listed."],
  ["Risk score", "NHTSA recalls and owner complaints, the number of owners and any accident the listing mentions."],
  ["Monthly cost", "Loan payment, fuel, insurance, maintenance and the value the car loses."],
] as const;

export function Landing() {
  return (
    <div className="min-h-screen">
      <header className="mx-auto flex max-w-6xl items-center justify-between px-4 py-4">
        <Wordmark />
        <nav className="flex items-center gap-2">
          <Link className={buttonClass("quiet")} to="/login">
            Sign in
          </Link>
        </nav>
      </header>

      <main>
        <section className="mx-auto grid max-w-6xl items-center gap-10 px-4 py-10 md:grid-cols-[1fr_22rem] md:py-16">
          <div>
            <h1 className="text-4xl font-black leading-[1.05] tracking-tight sm:text-6xl">
              Know what a used car really costs before you message the seller
            </h1>
            <p className="mt-5 max-w-[52ch] text-lg text-muted">
              AutoAgent is a browser extension that reads Craigslist and Cars.com car listings and puts a
              window sticker on each one.
            </p>
            <div className="mt-6 flex flex-wrap gap-3">
              <Link className={buttonClass()} to="/signup">
                Create an account
              </Link>
              <a className={buttonClass("secondary")} href="#how">
                See how it works
              </a>
            </div>
          </div>
          <div aria-label="Example scorecard">
            <p className="mb-1 text-sm font-bold text-muted">Example</p>
            <ScoreCard listing={EXAMPLE} />
          </div>
        </section>

        <section id="how" className="border-y border-line bg-paper">
          <div className="mx-auto max-w-6xl px-4 py-14">
            <h2 className="text-3xl font-black">How it works</h2>
            <ol className="mt-8 grid gap-8 md:grid-cols-3">
              {STEPS.map(([title, body], i) => (
                <li key={title} className="border-t-4 border-ink pt-3">
                  <h3 className="text-lg font-extrabold">
                    {i + 1}. {title}
                  </h3>
                  <p className="mt-2 text-muted">{body}</p>
                </li>
              ))}
            </ol>
          </div>
        </section>

        <section className="mx-auto max-w-6xl px-4 py-14">
          <h2 className="text-3xl font-black">Where the numbers come from</h2>
          <p className="mt-3 max-w-[60ch] text-muted">
            Fixed formulas work out every score, so the same car gets the same numbers. AI reads the listing
            text and explains the results. It never picks a score.
          </p>
          <dl className="mt-8 divide-y divide-line border-y-2 border-ink">
            {SOURCES.map(([name, body]) => (
              <div key={name} className="grid gap-1 py-4 md:grid-cols-[14rem_1fr]">
                <dt className="font-extrabold">{name}</dt>
                <dd className="max-w-[65ch] text-muted">{body}</dd>
              </div>
            ))}
          </dl>
        </section>
      </main>

      <footer className="bg-ink text-white">
        <p className="mx-auto max-w-6xl px-4 py-6 text-sm text-white/70">
          Scores are estimates, not appraisals or inspections. AutoAgent is not affiliated with Craigslist or
          Cars.com.
        </p>
      </footer>
    </div>
  );
}

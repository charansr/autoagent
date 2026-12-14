import { toFailure, useClient, type Failure } from "@autoagent/shared/client";
import type { Schemas } from "@autoagent/shared/types";
import { Button, ErrorState, inputClass } from "@autoagent/shared/ui/base";
import { useState, type FormEvent } from "react";

const AGES = ["18-24", "25-34", "35-44", "45-54", "55-64", "65+"] as const;
type Age = (typeof AGES)[number];

export function ProfileForm({
  initial,
  submitLabel,
  onSaved,
}: {
  initial?: Schemas["UserProfile"];
  submitLabel: string;
  onSaved: () => void;
}) {
  const client = useClient();
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<Failure | null>(null);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const miles = String(f.get("miles"));
    setBusy(true);
    setFailure(null);
    const r = await client.updateMe({
      zip_code: String(f.get("zip")) || null,
      age_bracket: (String(f.get("age")) || null) as Age | null,
      monthly_mileage_est: miles ? Number(miles) : null,
    });
    setBusy(false);
    if (r.ok) onSaved();
    else setFailure(toFailure(r));
  }

  return (
    <form onSubmit={(e) => void submit(e)} className="space-y-3 rounded border border-line bg-paper p-4">
      <label className="block text-sm font-bold">
        ZIP code
        <input
          name="zip"
          inputMode="numeric"
          pattern="\d{5}"
          title="Five digits"
          defaultValue={initial?.zip_code ?? ""}
          className={`mt-1 font-normal ${inputClass}`}
        />
      </label>
      <label className="block text-sm font-bold">
        Age
        <select name="age" defaultValue={initial?.age_bracket ?? ""} className={`mt-1 font-normal ${inputClass}`}>
          <option value="">Prefer not to say</option>
          {AGES.map((a) => (
            <option key={a}>{a}</option>
          ))}
        </select>
      </label>
      <label className="block text-sm font-bold">
        Miles driven per month
        <input
          name="miles"
          type="number"
          min={0}
          max={20000}
          defaultValue={initial?.monthly_mileage_est ?? ""}
          className={`mt-1 font-normal ${inputClass}`}
        />
      </label>
      {failure && <ErrorState failure={failure} />}
      <Button type="submit" disabled={busy}>
        {submitLabel}
      </Button>
    </form>
  );
}

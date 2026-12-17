import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { type Health, get, ownerKey } from "./api";

/** Whether this is the public site, and whether the machine that runs analyses is on. */
export function useHealth() {
  return useQuery({ queryKey: ["health"], queryFn: () => get<Health>("/health"), refetchInterval: 60_000 });
}

/** On the public site: the analysis machine's state, and where the owner enters their key. */
export function SiteStatus() {
  const { data } = useHealth();
  const [open, setOpen] = useState(false);
  const [saved, setSaved] = useState(ownerKey.get() !== "");
  if (!data?.owner_required) return null;

  return (
    <div className="relative flex items-center gap-3 text-sm">
      <span className="flex items-center gap-1.5 text-muted" title="New analyses and answers run on this machine">
        <span
          aria-hidden
          className="size-2 rounded-full"
          style={{ background: data.worker_online ? "var(--positive)" : "var(--neutral)" }}
        />
        Analysis machine {data.worker_online ? "online" : "offline"}
      </span>
      <button className="link" aria-expanded={open} onClick={() => setOpen(!open)}>
        {saved ? "Owner" : "Owner key"}
      </button>
      {open && (
        <form
          className="absolute top-8 right-0 z-30 grid w-72 gap-2 rounded-md bg-raised p-4 shadow-lg"
          onSubmit={(e) => {
            e.preventDefault();
            ownerKey.set(String(new FormData(e.currentTarget).get("key")).trim());
            setSaved(ownerKey.get() !== "");
            setOpen(false);
          }}
        >
          <label className="grid gap-1 text-muted">
            Owner key, kept only in this browser
            <input name="key" type="password" autoComplete="off" spellCheck={false} className="field text-base" />
          </label>
          <div className="flex gap-3">
            <button className="button">Save</button>
            {saved && (
              <button
                type="button"
                className="button-quiet"
                onClick={() => {
                  ownerKey.set("");
                  setSaved(false);
                  setOpen(false);
                }}
              >
                Forget
              </button>
            )}
          </div>
        </form>
      )}
    </div>
  );
}

/** Said while something waits for the analysis machine and it is off. */
export function WaitingNote({ waiting }: { waiting: boolean }) {
  const { data } = useHealth();
  if (!waiting || !data?.owner_required || data.worker_online) return null;
  return (
    <p className="mt-3 text-sm text-muted">
      The analysis machine is offline. This waits in the queue and runs when it is back.
    </p>
  );
}

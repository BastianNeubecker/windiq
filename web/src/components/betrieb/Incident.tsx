import type { IncidentView } from "@/lib/domain/incident";
import { Note, Panel } from "../ui";
import s from "./Betrieb.module.css";

export function Incident({ inc }: { inc: IncidentView }) {
  return (
    <>
      <Panel className={s.incident}>
        <div className={s.incSummary} data-testid="incident" data-source={inc.source}>
          <p className={s.incDate}>{`${inc.date} · ${inc.duration}`}</p>
          <h3 className={s.incTitle}>{inc.title}</h3>
          <p className={`${s.tag} ${inc.tag.tone === "red" ? s.tagRed : ""}`}>{inc.tag.text}</p>
        </div>
        <ol className={s.timeline}>
          {inc.events.map((e) => (
            <li key={e.time + e.head}>
              <p className={s.incTime}>{e.time}</p>
              <div>
                <p className={s.incHead}>{e.head}</p>
                <p className={s.incBody}>{e.body}</p>
              </div>
            </li>
          ))}
        </ol>
      </Panel>
      <Note>{inc.note}</Note>
    </>
  );
}

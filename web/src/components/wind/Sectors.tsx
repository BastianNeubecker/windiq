import { de } from "@/content/de";
import type { WindRoseData } from "@/lib/api/schemas";
import { directionLong, directionShort, dominantWindow, meanSpeed, sectorShares, type SectorShare } from "@/lib/domain/wind";
import { fmtNumber, fmtPercent, fmtSpeed, tpl } from "@/lib/format";
import { Panel, Responsive } from "../ui";
import s from "./Sectors.module.css";

const deg = (d: number) => `${fmtNumber(((d % 360) + 360) % 360)}°`;

export function directionText(data: WindRoseData) {
  const shares = sectorShares(data);
  const win = dominantWindow(shares);
  if (!win) return null;
  const inWin = new Set(win.indices);
  const rest = shares.filter((_, i) => !inWin.has(i));
  const startDeg = win.first.centerDeg - win.first.widthDeg / 2;
  const endDeg = win.last.centerDeg + win.last.widthDeg / 2;
  const vars = {
    share: fmtPercent(win.energyShare, 0),
    from: directionLong(win.first.centerDeg),
    to: directionLong(win.last.centerDeg),
    fromDeg: deg(startDeg),
    toDeg: deg(endDeg),
  };
  const speedIn = meanSpeed(win.indices.map((i) => shares[i]!));
  const speedOut = meanSpeed(rest);
  return {
    lead: tpl(de.wind.directionLead, vars),
    leadMobile: tpl(de.wind.directionLeadMobile, vars),
    body:
      speedIn !== null && speedOut !== null
        ? tpl(de.wind.directionBody, {
            n: win.indices.length,
            hours: fmtPercent(win.hourShare, 0),
            speed: fmtSpeed(speedIn, 1),
            restSpeed: fmtSpeed(speedOut, 1),
          })
        : null,
    inWin,
  };
}

function Bar({ share, max, strong }: { share: number | null; max: number; strong: boolean }) {
  const v = share ?? 0;
  return (
    <span className={s.bar}>
      <span className={`${s.fill} ${strong ? s.strong : ""}`} style={{ width: `${Math.max(0.5, (v / max) * 72)}%` }} />
      <span className={s.pct}>{fmtPercent(v)}</span>
    </span>
  );
}

export function Sectors({ data }: { data: WindRoseData }) {
  const shares = sectorShares(data);
  const text = directionText(data);
  const inWin = text?.inWin ?? new Set<number>();
  const order = shares.map((sh, i) => ({ sh, i })).sort((a, b) => (b.sh.energyShare ?? 0) - (a.sh.energyShare ?? 0));
  const max = Math.max(0.0001, ...shares.map((x) => x.energyShare ?? 0));
  const top = order.slice(0, 6);
  const others = order.slice(6);
  const otherShare = others.reduce((a, b) => a + (b.sh.energyShare ?? 0), 0);

  const name = (sh: SectorShare) => (
    <>
      <span className={s.dir} title={directionLong(sh.centerDeg)}>
        {directionShort(sh.centerDeg)}
      </span>
      <span className={s.deg}>{deg(sh.centerDeg)}</span>
    </>
  );

  const desktop = (
    <table className={s.table}>
      <caption className="visually-hidden">{tpl(de.wind.sectorCaption, { n: shares.length })}</caption>
      <thead>
        <tr>
          <th scope="col">{de.wind.colSector}</th>
          <th scope="col">{de.wind.colShare}</th>
          <th scope="col" className={s.num}>
            {de.wind.colHours}
          </th>
          <th scope="col" className={s.num}>
            {de.wind.colSpeed}
          </th>
        </tr>
      </thead>
      <tbody>
        {order.map(({ sh, i }) => (
          <tr key={sh.index}>
            <th scope="row">{name(sh)}</th>
            <td>
              <Bar share={sh.energyShare} max={max} strong={inWin.has(i)} />
            </td>
            <td className={s.num}>{fmtNumber(sh.hours)}</td>
            <td className={s.num}>{sh.meanHubMs !== null ? fmtSpeed(sh.meanHubMs, 1) : "–"}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );

  const mobile = (
    <table className={`${s.table} ${s.compact}`}>
      <caption className="visually-hidden">{tpl(de.wind.sectorCaption, { n: shares.length })}</caption>
      <thead className="visually-hidden">
        <tr>
          <th scope="col">{de.wind.colSector}</th>
          <th scope="col">{de.wind.colShare}</th>
        </tr>
      </thead>
      <tbody>
        {top.map(({ sh, i }) => (
          <tr key={sh.index}>
            <th scope="row">{name(sh)}</th>
            <td>
              <Bar share={sh.energyShare} max={max} strong={inWin.has(i)} />
            </td>
          </tr>
        ))}
        {others.length > 0 ? (
          <tr>
            <th scope="row">
              <span className={s.other}>{tpl(de.wind.others, { n: others.length })}</span>
            </th>
            <td>
              <Bar share={otherShare} max={max} strong={false} />
            </td>
          </tr>
        ) : null}
      </tbody>
    </table>
  );

  return (
    <Panel className={s.panel}>
      <Responsive desktop={desktop} mobile={mobile} />
    </Panel>
  );
}

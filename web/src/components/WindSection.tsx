import { de } from "@/content/de";
import type { PowerCurveData, WindRoseData } from "@/lib/api/schemas";
import { directionLong, directionShort, mostEnergeticSector, ratedSpeed, sectorShares } from "@/lib/domain/wind";
import { fmtNumber, fmtPercent, NBSP, tpl } from "@/lib/format";
import { Notice, TableDetails } from "./ui";
import { WindRoseChart } from "./WindRose";
import s from "./WindSection.module.css";

export function WindSection({ data, pc }: { data: WindRoseData; pc: PowerCurveData | null }) {
  const shares = sectorShares(data);
  if (shares.length === 0 || shares.every((x) => x.hours === 0)) return <Notice>{de.windRose.empty}</Notice>;
  const hasEnergy = shares.some((x) => x.energyShare !== null);
  const top = [...shares].sort((a, b) => (b.energyShare ?? b.frequency) - (a.energyShare ?? a.frequency)).slice(0, 5);
  const ex = mostEnergeticSector(shares);
  const description = tpl(de.windRose.chartDescription, { n: shares.length });
  const vRated = pc ? ratedSpeed(pc) : null;

  return (
    <div className={s.layout}>
      <WindRoseChart shares={shares} description={description} />
      <div className={s.text}>
        {ex && ex.energyShare !== null ? (
          <p className={s.example}>
            {tpl(de.windRose.example, {
              dir: directionLong(ex.centerDeg),
              freq: fmtPercent(ex.frequency),
              energy: fmtPercent(ex.energyShare),
            })}
          </p>
        ) : null}
        {!hasEnergy ? <p className={s.small}>{de.windRose.zeroEnergy}</p> : null}
        <table className={s.table}>
          <caption className="visually-hidden">{de.windRose.tableCaption}</caption>
          <thead>
            <tr>
              <th scope="col">{de.windRose.colDirection}</th>
              <th scope="col">{de.windRose.colHours}</th>
              <th scope="col">{de.windRose.colEnergy}</th>
              <th scope="col">{de.windRose.colWind}</th>
            </tr>
          </thead>
          <tbody>
            {top.map((x) => (
              <tr key={x.index}>
                <th scope="row">
                  {directionShort(x.centerDeg)} {fmtNumber(x.centerDeg)}°
                </th>
                <td>{fmtPercent(x.frequency)}</td>
                <td>{x.energyShare === null ? "–" : fmtPercent(x.energyShare)}</td>
                <td>{x.meanHubMs === null ? "–" : fmtNumber(x.meanHubMs, 1)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {pc ? (
          <p className={s.small}>
            {tpl(de.windRose.explanation, {
              rated: vRated === null ? "–" : fmtNumber(vRated),
              power: `${fmtNumber(pc.rated_power_kw / 1000, 1)}${NBSP}MW`,
              cutout: fmtNumber(pc.cut_out_ms),
            })}{" "}
            {de.windRose.curveNote}
          </p>
        ) : null}
        <p className={s.tiny}>{tpl(de.windRose.direction, { width: fmtNumber(shares[0]!.widthDeg) })}</p>
        <TableDetails summary="Alle Richtungen als Tabelle">
          <table>
            <thead>
              <tr>
                <th scope="col">{de.windRose.colDirection}</th>
                <th scope="col">Stunden</th>
                <th scope="col">Häufigkeit</th>
                <th scope="col">Energie in MWh</th>
                <th scope="col">Energieanteil</th>
                <th scope="col">v Nabe in m/s</th>
              </tr>
            </thead>
            <tbody>
              {shares.map((x) => (
                <tr key={x.index}>
                  <th scope="row">
                    {directionShort(x.centerDeg)} {fmtNumber(x.centerDeg)}°
                  </th>
                  <td data-num>{fmtNumber(x.hours)}</td>
                  <td data-num>{fmtPercent(x.frequency)}</td>
                  <td data-num>{fmtNumber(x.energyMwh)}</td>
                  <td data-num>{x.energyShare === null ? "–" : fmtPercent(x.energyShare)}</td>
                  <td data-num>{x.meanHubMs === null ? "–" : fmtNumber(x.meanHubMs, 2)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableDetails>
      </div>
    </div>
  );
}

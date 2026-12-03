export default function RugbyPitch({ rucks }) {
  return (
    <div className="rugby-pitch">
      <div className="pitch-line line-22-left" />
      <div className="pitch-line line-half" />
      <div className="pitch-line line-22-right" />
      <div className="pitch-horizontal horizontal-1" />
      <div className="pitch-horizontal horizontal-2" />

      {rucks.map((ruck) => {
        const x = Math.max(0, Math.min(100, Number(ruck.x_ruck) || 0))
        const y = Math.max(0, Math.min(100, Number(ruck.y_ruck) || 0))
        const contest = ruck.contest_ruck === 'oui'

        return (
          <div
            key={ruck.uuid_ruck}
            className={
              contest
                ? 'ruck-point contest'
                : 'ruck-point no-contest'
            }
            style={{
              left: `${x}%`,
              top: `${100 - y}%`
            }}
            title={`Ruck ${ruck.ordre_ruck}
Contest : ${contest ? 'oui' : 'non'}
Durée : ${ruck.duree_ruck ?? '-'}`}
          />
        )
      })}
    </div>
  )
}

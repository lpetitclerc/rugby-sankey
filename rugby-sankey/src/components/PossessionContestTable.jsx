import { useMemo } from 'react'

function grouperParPossession(rucks) {
  const map = new Map()

  rucks.forEach((ruck) => {
    const uuid = ruck.uuid_possession

    if (!map.has(uuid)) {
      map.set(uuid, {
        uuid_possession: uuid,
        rucks: []
      })
    }

    map.get(uuid).rucks.push(ruck)
  })

  return Array.from(map.values()).map((possession) => ({
    ...possession,
    rucks: possession.rucks.sort(
      (a, b) => Number(a.ordre_ruck) - Number(b.ordre_ruck)
    )
  }))
}

export default function PossessionContestTable({
  rucks,
  onPossessionClick
}) {
  const possessions = useMemo(
    () => grouperParPossession(rucks),
    [rucks]
  )

  return (
    <div className="contest-table">
      {possessions.map((possession) => (
        <div
          className="contest-row"
          key={possession.uuid_possession}
        >
          <button
            className="video-link"
            onClick={() =>
              onPossessionClick({
                uuid_possession: possession.uuid_possession
              })
            }
            title="Voir la vidéo"
          >
            ▶
          </button>

          <div className="contest-possession-id">
            {possession.uuid_possession}
          </div>

          <div className="contest-dots">
            {possession.rucks.map((ruck) => (
              <div
                key={ruck.uuid_ruck}
                className={
                  ruck.contest_ruck === 'oui'
                    ? 'contest-dot yes'
                    : 'contest-dot no'
                }
                title={`Ruck ${ruck.ordre_ruck}`}
              >
                {ruck.ordre_ruck}
              </div>
            ))}
          </div>
        </div>
      ))}
    </div>
  )
}

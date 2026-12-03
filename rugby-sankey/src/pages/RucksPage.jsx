import {
  useEffect,
  useMemo,
  useState
} from 'react'

import { supabase }
  from '../lib/supabase'

import RugbyPitch
  from '../components/RugbyPitch'

import PossessionContestTable
  from '../components/PossessionContestTable'

import VideoPlayer
  from '../components/VideoPlayer'

import '../App.css'


function RucksPage({
  saison,
  journee,
  matchId
}) {

  const [rucks, setRucks] =
    useState([])

  const [loading, setLoading] =
    useState(true)

  const [error, setError] =
    useState(null)

  const [
    selectedPossession,
    setSelectedPossession
  ] = useState(null)


    useEffect(() => {
    if (matchId) {
        chargerRucks()
    }
    }, [matchId])


  async function chargerRucks() {

    setLoading(true)
    setError(null)

    let query = supabase
  .from('v_ruck')
  .select('*')

if (matchId) {
  query = query.eq(
    'uuid_match',
    matchId
  )
}

const {
  data,
  error
} = await query
  .order(
    'uuid_possession',
    {
      ascending: true
    }
  )
  .order(
    'ordre_ruck',
    {
      ascending: true
    }
  )
      .order(
        'uuid_possession',
        {
          ascending: true
        }
      )

    if (error) {

      console.error(
        'Erreur v_ruck :',
        error
      )

      setError(error.message)

    } else {

      setRucks(data || [])

    }

    setLoading(false)
  }


  /*
   * Rucks de l'équipe à domicile
   */
  const rucksDomicile =
    useMemo(
      () =>
        rucks.filter(
          ruck =>
            ruck.equipe_domicile === 1
        ),
      [rucks]
    )


  /*
   * Rucks de l'équipe visiteuse
   */
  const rucksVisiteur =
    useMemo(
      () =>
        rucks.filter(
          ruck =>
            ruck.equipe_domicile === 0
        ),
      [rucks]
    )


  const statsDomicile =
    calculerStats(rucksDomicile)

  const statsVisiteur =
    calculerStats(rucksVisiteur)


  if (loading) {

    return (
      <div className="page">
        <div className="loading">
          Chargement des rucks...
        </div>
      </div>
    )
  }


  return (

    <div className="page">

      <header className="page-header">

        <div>

          <h1>
            Rucks & Contests
          </h1>

          <p>
            Analyse des contests de ruck
          </p>

        </div>

        <button
          className="refresh-button"
          onClick={chargerRucks}
        >
          ↻ Actualiser
        </button>

      </header>


      {error && (

        <div className="error">
          Erreur Supabase :
          {' '}
          {error}
        </div>

      )}


      {/* KPI */}

      <section className="ruck-kpis">

        <Kpi
          label="Rucks"
          value={rucks.length}
        />

        <Kpi
          label="Contests"
          value={
            rucks.filter(
              r =>
                r.contest_ruck === 'oui'
            ).length
          }
        />

        <Kpi
          label="% contest"
          value={
            formatPercentage(
              rucks.filter(
                r =>
                  r.contest_ruck === 'oui'
              ).length,
              rucks.length
            )
          }
        />

        <Kpi
          label="Rucks domicile"
          value={rucksDomicile.length}
        />

        <Kpi
          label="Rucks visiteur"
          value={rucksVisiteur.length}
        />

      </section>


      {/* TERRAINS */}

      <section className="pitches-grid">

        <div className="analysis-card">

          <div className="card-title">

            <h2>
              Rucks domicile
            </h2>

            <span>
              {
                statsDomicile.contests
              }
              {' / '}
              {
                statsDomicile.total
              }
              {' contests'}
            </span>

          </div>

          <RugbyPitch
            rucks={rucksDomicile}
          />

          <ZoneStats
            stats={statsDomicile}
          />

        </div>


        <div className="analysis-card">

          <div className="card-title">

            <h2>
              Rucks visiteur
            </h2>

            <span>
              {
                statsVisiteur.contests
              }
              {' / '}
              {
                statsVisiteur.total
              }
              {' contests'}
            </span>

          </div>

          <RugbyPitch
            rucks={rucksVisiteur}
          />

          <ZoneStats
            stats={statsVisiteur}
          />

        </div>

      </section>


      {/* SUIVI POSSESSION */}

      <section className="analysis-card">

        <div className="card-title">

          <div>

            <h2>
              Suivi des contests
            </h2>

            <p>
              Une ligne = une possession
            </p>

          </div>

        </div>

        <PossessionContestTable
          rucks={rucks}
          onPossessionClick={
            setSelectedPossession
          }
        />

      </section>


      {/* VIDEO */}

      {selectedPossession && (

        <VideoPlayer
            possession={selectedPossession}
            saison={saison}
            journee={journee}
            onClose={() =>
                setSelectedPossession(null)
            }
        />

      )}

    </div>
  )
}


/*
 * KPI
 */

function Kpi({
  label,
  value
}) {

  return (

    <div className="ruck-kpi">

      <strong>
        {value}
      </strong>

      <span>
        {label}
      </span>

    </div>

  )
}


/*
 * STATS PAR ZONE
 */

function ZoneStats({
  stats
}) {

  const zones = [
    {
      key: 'zone_embut_22',
      label: 'En-but → 22'
    },
    {
      key: 'zone_22_50',
      label: '22 → 50'
    },
    {
      key: 'zone_50_22',
      label: '50 → 22'
    },
    {
      key: 'zone_22_embut',
      label: '22 → en-but'
    }
  ]

  return (

    <div className="zone-stats">

      {zones.map(
        zone => {

          const data =
            stats.zones[
              zone.key
            ] || {
              total: 0,
              contests: 0
            }

          return (

            <div
              className="zone-stat"
              key={zone.key}
            >

              <span className="zone-label">
                {zone.label}
              </span>

              <strong>
                {data.contests}
                {' / '}
                {data.total}
              </strong>

              <span>
                {
                  formatPercentage(
                    data.contests,
                    data.total
                  )
                }
              </span>

            </div>

          )
        }
      )}

    </div>
  )
}


/*
 * CALCULS
 */

function calculerStats(
  rucks
) {

  const result = {

    total:
      rucks.length,

    contests:
      rucks.filter(
        ruck =>
          ruck.contest_ruck
          === 'oui'
      ).length,

    zones: {}

  }


  rucks.forEach(
    ruck => {

      const zone =
        ruck.zone_ruck
        || 'N/A'

      if (
        !result.zones[zone]
      ) {

        result.zones[zone] = {
          total: 0,
          contests: 0
        }

      }

      result
        .zones[zone]
        .total += 1

      if (
        ruck.contest_ruck
        === 'oui'
      ) {

        result
          .zones[zone]
          .contests += 1

      }

    }
  )


  return result
}


function formatPercentage(
  value,
  total
) {

  if (!total) {
    return '0 %'
  }

  return (
    Math.round(
      value
      / total
      * 100
    )
    + ' %'
  )
}


export default RucksPage
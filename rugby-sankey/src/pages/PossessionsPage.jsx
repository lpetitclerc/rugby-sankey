import {
  useCallback,
  useEffect,
  useMemo,
  useState
} from 'react'

import { supabase } from '../lib/supabase'

import SankeyDiagram
  from '../components/SankeyDiagram'

import RugbyPitch
  from '../components/RugbyPitch'

import PossessionContestTable
  from '../components/PossessionContestTable'

import VideoPlayer
  from '../components/VideoPlayer'

import '../App.css'

const ruckDurationLabels = ['1', '2', '3', '4', '5', '6', '+6s']
const ruckTerrainLabels = ['Gain terrain', 'Neutre', 'Perte de terrain']

function RuckStats({ rucks }) {
  const durations = Array(ruckDurationLabels.length).fill(0)
  const terrain = Array(ruckTerrainLabels.length).fill(0)

  for (const ruck of rucks) {
    const duration = Number(ruck.duree_ruck)
    if (Number.isInteger(duration) && duration >= 1) {
      durations[Math.min(duration, 7) - 1]++
    }

    const metres = Number.parseFloat(ruck.gain_metres_ruck)
    if (Number.isFinite(metres)) {
      if (metres > 2) terrain[0]++
      else if (metres < -2) terrain[2]++
      else terrain[1]++
    }
  }

  return (
    <div className="possession-ruck-stats">
      {[
        { title: 'Durées des rucks (s)', labels: ruckDurationLabels, counts: durations },
        { title: 'Gain de terrain par ruck', labels: ruckTerrainLabels, counts: terrain }
      ].map(({ title, labels, counts }) => (
        <table key={title}>
          <caption>{title}</caption>
          <thead>
            <tr>
              {labels.map((label) => <th key={label} scope="col">{label}</th>)}
            </tr>
          </thead>
          <tbody>
            <tr>
              {labels.map((label, index) => <td key={label}>{counts[index]}</td>)}
            </tr>
          </tbody>
        </table>
      ))}
    </div>
  )
}

function PossessionsPage({
  saison,
  journee,
  matchId
}) {

  const [
    possessions,
    setPossessions
  ] = useState([])
  const [
    selectedPossession,
    setSelectedPossession
  ] = useState(null)

  const [
    selectedPossessions,
    setSelectedPossessions
  ] = useState(null)

  const [rucks, setRucks] = useState([])
  const [teamFilter, setTeamFilter] = useState('all')

  const [
    loading,
    setLoading
  ] = useState(true)

  const [
    error,
    setError
  ] = useState(null)

  const chargerPossessions = useCallback(async () => {

    setLoading(true)
    setError(null)
    setSelectedPossessions(null)
    setSelectedPossession(null)

    if (!matchId) {
      setPossessions([])
      setRucks([])
      setLoading(false)
      return
    }

    const [possessionsResult, rucksResult] = await Promise.all([
      supabase
      .from(
        'v_recuperation_possession'
      )
      .select('*')
      .eq('uuid_match', matchId)
      .order(
        'ordre_possession',
        {
          ascending: true
        }
      ),
      supabase
        .from('v_ruck')
        .select('*')
        .eq('uuid_match', matchId)
        .order('uuid_possession', { ascending: true })
        .order('ordre_ruck', { ascending: true })
    ])

    if (possessionsResult.error || rucksResult.error) {
      const loadError =
        possessionsResult.error || rucksResult.error
      console.error(loadError)
      setError(loadError.message)
      setPossessions([])
      setRucks([])
    } else {
      setPossessions(possessionsResult.data || [])
      setRucks(rucksResult.data || [])
    }

    setLoading(false)
  }, [matchId])

  useEffect(() => {
    chargerPossessions()
  }, [chargerPossessions])

  const filteredRucks = useMemo(() => {
    const possessionIds = selectedPossessions
      ? new Set(
          selectedPossessions.map(
            (possession) => possession.uuid_possession
          )
        )
      : null

    return rucks.filter((ruck) => {
      const matchesPossession =
        !possessionIds ||
        possessionIds.has(ruck.uuid_possession)
      const homeSide = Number(ruck.equipe_domicile) === 1
      const matchesTeam =
        teamFilter === 'all' ||
        (teamFilter === 'home' && homeSide) ||
        (teamFilter === 'away' && Number(ruck.equipe_domicile) === 0)

      return matchesPossession && matchesTeam
    })
  }, [rucks, selectedPossessions, teamFilter])

  const filteredPossessions = useMemo(() => {
    if (!selectedPossessions) {
      return possessions
    }

    const possessionIds = new Set(
      selectedPossessions.map(
        (possession) => possession.uuid_possession
      )
    )

    return possessions.filter(
      (possession) =>
        possessionIds.has(possession.uuid_possession)
    )
  }, [possessions, selectedPossessions])

  const filteredContestRucks = useMemo(() => {
    const possessionIds = new Set(
      filteredPossessions.map(
        (possession) => possession.uuid_possession
      )
    )

    return rucks.filter(
      (ruck) => possessionIds.has(ruck.uuid_possession)
    )
  }, [rucks, filteredPossessions])

  return (
    <div className="app">

      <header className="header">

        <div>
          <h1>
            Analyse des possessions
          </h1>

          <p>
            Analyse vidéo rugby
          </p>
        </div>

        <button
          onClick={
            chargerPossessions
          }
        >
          ↻ Actualiser
        </button>

      </header>

      <main>

        {error && (
          <div className="error">
            {error}
          </div>
        )}

        <div className="stats">

          <strong>
            {possessions.length}
          </strong>

          <span>
            possessions
          </span>

        </div>

        {loading ? (

          <div className="loading">
            Chargement des possessions...
          </div>

        ) : (

          <SankeyDiagram
            possessions={possessions}
            onLinkClick={
              setSelectedPossessions
            }
          />

        )}

        {!loading && (
          <section className="possession-rucks-layout">
            <div className="analysis-card">
              <div className="card-title">
                <div>
                  <h2>Terrain des possessions</h2>
                  <p>{filteredRucks.length} rucks affichés</p>
                </div>
                <div className="ruck-team-filters" aria-label="Filtrer par équipe">
                  {[
                    ['all', 'Toutes les équipes'],
                    ['home', 'Domicile'],
                    ['away', 'Extérieur']
                  ].map(([value, label]) => (
                    <button
                      key={value}
                      type="button"
                      className={
                        teamFilter === value
                          ? 'ruck-team-filter active'
                          : 'ruck-team-filter'
                      }
                      aria-pressed={teamFilter === value}
                      onClick={() => setTeamFilter(value)}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              </div>
              <RugbyPitch rucks={filteredRucks} />
              <RuckStats rucks={filteredRucks} />
            </div>

            <div className="analysis-card">
              <div className="card-title">
                <div>
                  <h2>Suivi des contests</h2>
                  <p>
                    {filteredPossessions.length} possessions
                    {selectedPossessions
                      ? ' dans la sélection du Sankey'
                      : ''}
                  </p>
                </div>
              </div>
              <PossessionContestTable
                rucks={filteredContestRucks}
                onPossessionClick={setSelectedPossession}
              />
            </div>
          </section>
        )}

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

      </main>

    </div>
  )
}

export default PossessionsPage

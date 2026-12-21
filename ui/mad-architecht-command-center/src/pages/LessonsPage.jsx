import { useState, useEffect, useMemo, useRef } from 'react'
import { BookOpen, Send, ChevronRight, ExternalLink, GraduationCap, Flame, CheckCircle2, Circle, ChevronDown, ChevronUp, Sparkles, Wand2, Code2, AlignLeft, List, Map, Radio, HeartPulse, Dumbbell, DollarSign, Mic2, Wrench, Leaf, Brain, Camera, ChefHat, Scale, Globe2, Music2, Zap, ToggleRight, AlertTriangle } from 'lucide-react'
import { api } from '../api/client'
import { TutorJourneyRail, OutcomesCard } from '../components/TutorJourneyRail'
import { LessonGateNotice, LessonManifestCard, StallNotice } from '../components/LessonDelivery'
import LessonContent from '../components/LessonContent'
import LessonStudyActions from '../components/LessonStudyActions'
import '../components/atlas-workspace.css'
import useIsMobile, { COMPACT_WORKSPACE_QUERY } from '../lib/useIsMobile'
import { usePageMemory } from '../lib/PageMemory'

// ─── Expanded module catalog ──────────────────────────────────────────────────
const FALLBACK_MODULE_TRACKS = [
  // Outdoors & Survival
  { id: 'wilderness-survival', label: 'Wilderness Navigation + Survival', topic: 'Wilderness navigation survival and safety fundamentals', summary: 'Field-ready navigation, shelter, water, and risk management.', category: 'Outdoors', icon: '🏕️', lessonType: 'knowledge' },
  { id: 'hunting-fishing', label: 'Hunting + Fishing', topic: 'Hunting and fishing safety ethics and field basics', summary: 'Ethical harvest, gear discipline, and field-readiness.', category: 'Outdoors', icon: '🎣', lessonType: 'knowledge' },
  { id: 'horticulture-weather', label: 'Horticulture + Weather', topic: 'Horticulture botany and weather pattern literacy basics', summary: 'Plant care, growth cycles, and weather-aware stewardship.', category: 'Outdoors', icon: '🌱', lessonType: 'knowledge' },
  { id: 'homesteading', label: 'Homesteading Basics', topic: 'Homesteading self-sufficiency food preservation and land management', summary: 'Practical self-reliance skills from garden to pantry.', category: 'Outdoors', icon: '🏡', lessonType: 'knowledge' },

  // Emergency & Safety
  { id: 'ham-radio', label: 'Ham Radio', topic: 'Ham radio fundamentals call signs and emergency comms basics', summary: 'Radio literacy for communication and emergency readiness.', category: 'Emergency', icon: '📡', lessonType: 'knowledge' },
  { id: 'emt-emergency-management', label: 'EMT + Emergency Mgmt', topic: 'EMT and emergency management triage and incident fundamentals', summary: 'Triage, ICS awareness, and scene safety fundamentals.', category: 'Emergency', icon: '🚑', lessonType: 'knowledge' },
  { id: 'first-aid-cpr', label: 'First Aid + CPR', topic: 'First aid CPR and emergency response fundamentals', summary: 'Life-saving techniques every operator should know.', category: 'Emergency', icon: '❤️‍🩹', lessonType: 'checklist' },
  { id: 'situational-awareness', label: 'Situational Awareness', topic: 'Situational awareness threat assessment and decision making under pressure', summary: 'See more, react faster, stay ahead of the curve.', category: 'Emergency', icon: '👁️', lessonType: 'scenario' },

  // Business & Finance
  { id: 'personal-finance', label: 'Personal Finance', topic: 'Personal finance budgeting investing and wealth building fundamentals', summary: 'Budget, invest, and grow wealth systematically.', category: 'Business', icon: '💰', lessonType: 'knowledge' },
  { id: 'entrepreneurship', label: 'Entrepreneurship', topic: 'Entrepreneurship business model design and startup fundamentals', summary: 'Build and validate business ideas that survive contact with reality.', category: 'Business', icon: '🚀', lessonType: 'knowledge' },
  { id: 'sales-persuasion', label: 'Sales + Persuasion', topic: 'Sales persuasion influence and negotiation fundamentals', summary: 'Ethical influence, objection handling, and closing frameworks.', category: 'Business', icon: '🤝', lessonType: 'scenario' },
  { id: 'investing', label: 'Investing Fundamentals', topic: 'Investing stocks bonds real estate and portfolio management basics', summary: 'Allocate capital intelligently across asset classes.', category: 'Business', icon: '📈', lessonType: 'knowledge' },
  { id: 'legal-basics', label: 'Legal Basics', topic: 'Legal literacy contracts business law and liability fundamentals', summary: 'Know your rights and liabilities before signing anything.', category: 'Business', icon: '⚖️', lessonType: 'knowledge' },

  // Health & Fitness
  { id: 'fitness-training', label: 'Fitness + Training', topic: 'Strength training exercise programming and physical fitness fundamentals', summary: 'Build a training system that compounds over time.', category: 'Health', icon: '💪', lessonType: 'checklist' },
  { id: 'nutrition', label: 'Nutrition Science', topic: 'Nutrition macronutrients micronutrients and diet optimization basics', summary: 'Fuel performance and recovery through smarter eating.', category: 'Health', icon: '🥗', lessonType: 'knowledge' },
  { id: 'mental-health', label: 'Mental Resilience', topic: 'Mental health resilience stress management and cognitive performance', summary: 'Build psychological durability for high-stakes environments.', category: 'Health', icon: '🧠', lessonType: 'knowledge' },
  { id: 'sleep-recovery', label: 'Sleep + Recovery', topic: 'Sleep optimization recovery protocols and human performance science', summary: 'Recover harder, perform better, think clearer.', category: 'Health', icon: '😴', lessonType: 'knowledge' },

  // Human Systems
  { id: 'human-systems-neurobiology', label: 'Human Systems / Neurobiology / Stress & Recovery', topic: 'Human systems neurobiology stress recovery and resilience fundamentals', summary: 'Understand how stress, regulation, sleep, and recovery shape behavior and wellbeing.', category: 'Human Systems', icon: '🧠', lessonType: 'knowledge' },
  { id: 'environmental-human-dynamics', label: 'Environmental Human Dynamics', topic: 'Environmental human dynamics climate stress and human behavior in context', summary: 'Learn how environmental conditions affect physiology, thinking, and real-world decisions.', category: 'Human Systems', icon: '🌍', lessonType: 'scenario' },
  { id: 'mind-body-resilience', label: 'Mind-Body Resilience', topic: 'Mind-body resilience stress recovery and nervous system regulation fundamentals', summary: 'Build durable physical and mental resilience through intentional recovery habits.', category: 'Human Systems', icon: '⚖️', lessonType: 'checklist' },

  // Technology & AI
  { id: 'python-programming', label: 'Python Programming', topic: 'Python programming fundamentals syntax and problem solving', summary: 'Write clean, purposeful Python from day one.', category: 'Technology', icon: '🐍', lessonType: 'code' },
  { id: 'ai-ml-basics', label: 'AI + Machine Learning', topic: 'Artificial intelligence machine learning and LLM fundamentals', summary: 'Understand how AI thinks, learns, and makes decisions.', category: 'Technology', icon: '🤖', lessonType: 'knowledge' },
  { id: 'cybersecurity', label: 'Cybersecurity Basics', topic: 'Cybersecurity threat models OPSEC and digital hygiene fundamentals', summary: 'Protect your assets, identity, and systems from real threats.', category: 'Technology', icon: '🔐', lessonType: 'knowledge' },
  { id: 'networking', label: 'Computer Networking', topic: 'Computer networking TCP/IP DNS routing and protocols', summary: 'Understand how the internet actually works under the hood.', category: 'Technology', icon: '🌐', lessonType: 'knowledge' },
  { id: 'linux-cli', label: 'Linux + CLI', topic: 'Linux command line shell scripting and system administration basics', summary: 'Own the terminal and stop fearing the command line.', category: 'Technology', icon: '🖥️', lessonType: 'code' },

  // Creative & Communication
  { id: 'writing-storytelling', label: 'Writing + Storytelling', topic: 'Clear writing persuasive communication and storytelling fundamentals', summary: 'Say exactly what you mean, compellingly.', category: 'Creative', icon: '✍️', lessonType: 'writing' },
  { id: 'public-speaking', label: 'Public Speaking', topic: 'Public speaking presentation and communication confidence fundamentals', summary: 'Own any room, camera, or stage with authority.', category: 'Creative', icon: '🎙️', lessonType: 'scenario' },
  { id: 'photography', label: 'Photography', topic: 'Photography composition lighting and camera fundamentals', summary: 'See light differently and capture it intentionally.', category: 'Creative', icon: '📸', lessonType: 'knowledge' },
  { id: 'music-theory', label: 'Music Theory', topic: 'Music theory notes scales chords and harmony fundamentals', summary: 'Learn the language of music from first principles.', category: 'Creative', icon: '🎵', lessonType: 'knowledge' },

  // Life Skills
  { id: 'cooking-culinary', label: 'Culinary Arts', topic: 'Cooking culinary techniques knife skills and flavor fundamentals', summary: 'Cook intentionally, not by accident.', category: 'Life Skills', icon: '👨‍🍳', lessonType: 'checklist' },
  { id: 'auto-mechanics', label: 'Auto Mechanics', topic: 'Automotive mechanics vehicle maintenance and basic repair fundamentals', summary: 'Diagnose and fix common vehicle issues yourself.', category: 'Life Skills', icon: '🔧', lessonType: 'checklist' },
  { id: 'home-repair', label: 'Home Repair + DIY', topic: 'Home repair plumbing electrical and construction fundamentals', summary: 'Fix things before calling someone else to fix them.', category: 'Life Skills', icon: '🏠', lessonType: 'checklist' },
  { id: 'leadership', label: 'Leadership + Management', topic: 'Leadership team management decision making and organizational effectiveness', summary: 'Lead through clarity, not authority.', category: 'Life Skills', icon: '🎯', lessonType: 'scenario' },
  { id: 'critical-thinking', label: 'Critical Thinking', topic: 'Critical thinking logical reasoning cognitive bias and decision frameworks', summary: 'Think cleaner, decide better, get manipulated less.', category: 'Life Skills', icon: '🔍', lessonType: 'knowledge' },
  { id: 'language-learning', label: 'Language Learning', topic: 'Language acquisition methodology vocabulary and communication practice', summary: 'Learn any language faster with the right mental model.', category: 'Life Skills', icon: '🗣️', lessonType: 'knowledge' },
]

const FEATURED_MODULE_IDS = [
  'human-systems-neurobiology',
  'mind-body-resilience',
  'environmental-human-dynamics',
  'wilderness-survival',
  'emt-emergency-management',
  'personal-finance',
  'writing-storytelling',
]

const LESSON_TYPE_FILTERS = ['all', 'knowledge', 'checklist', 'scenario', 'writing', 'code']

function getBillingWarningState(billingUsage = null) {
  const warningLevel = String(billingUsage?.warning_level || 'normal')
  const percentUsed = Number.isFinite(Number(billingUsage?.usage?.percent_used))
    ? Math.round(Number(billingUsage.usage.percent_used))
    : 0
  const show = ['elevated', 'critical', 'blocked'].includes(warningLevel)
  const color = warningLevel === 'blocked'
    ? '#ef4444'
    : warningLevel === 'critical'
      ? '#f97316'
      : '#f59e0b'
  const text = String(billingUsage?.warning_message || '').trim() || 'Usage is trending high for your current plan.'
  return { warningLevel, show, color, text, percentUsed }
}

// ─── Lesson type → adaptive UI config ────────────────────────────────────────
const LESSON_TYPE_CONFIG = {
  code:      { label: 'Code Editor',     icon: '💻', color: 'var(--mm-color-agent-default)', hint: 'Write your solution in the editor below.' },
  knowledge: { label: 'Open Response',   icon: '📝', color: 'var(--mm-color-agent-default)', hint: 'Write your answer or explanation in the field below.' },
  writing:   { label: 'Writing Exercise',icon: '✍️', color: 'var(--mm-color-agent-default)', hint: 'Compose your response — focus on clarity and structure.' },
  checklist: { label: 'Skills Checklist',icon: '✅', color: 'var(--mm-color-agent-default)', hint: 'Check off each step as you complete or review it.' },
  scenario:  { label: 'Scenario Response',icon: '🎭', color: 'var(--mm-color-agent-default)', hint: 'Describe how you would handle the given scenario.' },
}

// ─── Detect lesson type from topic/module ─────────────────────────────────────
function detectLessonType(topic = '', moduleTrack = null) {
  const explicitType = moduleTrack?.lessonType || moduleTrack?.lesson_type
  if (explicitType) return explicitType
  const t = topic.toLowerCase()
  if (/python|javascript|code|programming|script|function|class|loop|algorithm/.test(t)) return 'code'
  if (/write|writing|essay|story|blog|narrative|copywriting/.test(t)) return 'writing'
  if (/checklist|step|procedure|protocol|maintenance|repair|install/.test(t)) return 'checklist'
  if (/scenario|role|situation|crisis|negotiat|conflict/.test(t)) return 'scenario'
  return 'knowledge'
}

function normalizeModuleTrack(track) {
  if (!track || typeof track !== 'object') return track
  return {
    ...track,
    lessonType: track.lessonType || track.lesson_type || 'knowledge',
  }
}

function normalizeSearchValue(value = '') {
  return String(value || '')
    .toLowerCase()
    .replace(/\s+/g, ' ')
    .trim()
}

function formatSourceLabel(source = '') {
  return String(source || '')
    .replace(/[_-]+/g, ' ')
    .replace(/\b\w/g, char => char.toUpperCase())
    .trim()
}

// ─── Category grouping for sidebar ───────────────────────────────────────────
const CATEGORIES = ['Outdoors', 'Emergency', 'Business', 'Health', 'Human Systems', 'Technology', 'Creative', 'Life Skills']
const CATEGORY_ICONS = { Outdoors: '🏕️', Emergency: '🚑', Business: '💼', Health: '💪', 'Human Systems': '🧠', Technology: '💻', Creative: '🎨', 'Life Skills': '🔑' }

export default function LessonsPage({ setPage, embedded = false, sharedState, loadSharedState, onFocusChange, workspace, onOpenTutor }) {
  const [atlasState, setAtlasState] = useState(null)
  const [topic, setTopic]           = useState('')
  const [localCode, setLocalCode] = useState('')
  const code = workspace ? workspace.values.lesson_response : localCode
  const setCode = workspace ? value => workspace.update('lesson_response', value) : setLocalCode
  const [result, setResult]         = useState(null)
  const [lessonGate, setLessonGate] = useState(null)
  const [loading, setLoading]       = useState(false)
  const [moduleCatalog, setModuleCatalog] = useState(FALLBACK_MODULE_TRACKS)
  const [moduleSearch, setModuleSearch] = useState('')
  const [lessonTypeFilter, setLessonTypeFilter] = useState('all')
  const isMobile = useIsMobile(COMPACT_WORKSPACE_QUERY)
  const [sidebarCollapsed, setSidebarCollapsed] = useState(isMobile)
  const [expandedModules, setExpandedModules] = useState({})
  const [adaptiveUI, setAdaptiveUI] = useState(embedded)
  const [activeTrack, setActiveTrack] = useState(null)
  const [lastSelectedModuleId, setLastSelectedModuleId] = useState('')
  const [localChecklist, setLocalChecklist] = useState({})
  const checklistState = workspace ? workspace.values.checklist : localChecklist
  const setChecklistState = workspace ? value => workspace.update('checklist', value) : setLocalChecklist
  const [categoryFilter, setCategoryFilter] = useState(null)
  const [atlasLibrary, setAtlasLibrary] = useState(null)
  const [billingUsage, setBillingUsage] = useState(null)
  const [journeyStageOverride, setJourneyStageOverride] = useState(null)
  const [stateError, setStateError] = useState('')
  const [libraryError, setLibraryError] = useState('')
  const [moduleError, setModuleError] = useState('')
  const [usageError, setUsageError] = useState('')
  const draftLessonId = useRef(null)
  const draftExerciseKey = useRef('')
  const lessonScroll = useRef(null)
  const practiceStart = useRef(null)
  const [showSettings, setShowSettings] = useState(false)
  const [focusedReading, setFocusedReading] = usePageMemory('atlas:reading:focused', false)
  const [readingSize, setReadingSize] = usePageMemory('atlas:reading:size', 'standard')
  const [spaciousReading, setSpaciousReading] = usePageMemory('atlas:reading:spacious', false)
  const readingOptionsButton = useRef(null)
  useEffect(() => { onFocusChange?.(focusedReading) }, [focusedReading, onFocusChange])
  const jumpToLesson = () => {
    lessonScroll.current?.focus({ preventScroll: true })
    lessonScroll.current?.scrollTo({ top: 0 })
  }
  const jumpToPractice = () => {
    practiceStart.current?.focus({ preventScroll: true })
    practiceStart.current?.scrollIntoView({ block: 'start' })
  }
  useEffect(() => {
    if (!sharedState) return
    setAtlasState(sharedState)
    setActiveTrack(sharedState.active_module ? normalizeModuleTrack(sharedState.active_module) : null)
    const lessonId = sharedState.lesson_id || null
    const exercise = sharedState.current_exercise
    const exerciseKey = JSON.stringify(exercise || null)
    if (lessonId !== draftLessonId.current || exerciseKey !== draftExerciseKey.current) {
      draftExerciseKey.current = exerciseKey
      if (!workspace) {
        setCode(exercise?.starter_response || Object.values(exercise?.starter_files || {})[0] || '')
        setChecklistState({})
      }
    }
    if (lessonId !== draftLessonId.current) {
      draftLessonId.current = lessonId
      setResult(null)
      setLessonGate(null)
      lessonScroll.current?.scrollTo({ top: 0 })
    }
  }, [sharedState])
  const [showTopOverview, setShowTopOverview] = useState(() => {
    try {
      const stored = window.localStorage.getItem('atlas.lesson.showTopOverview')
      return stored === 'true'
    } catch {
      return false
    }
  })
  const [showAdvancedTools, setShowAdvancedTools] = useState(() => {
    try {
      const stored = window.localStorage.getItem('atlas.lesson.showAdvancedTools')
      return stored === null ? false : stored === 'true'
    } catch {
      return false
    }
  })
  useEffect(() => {
    try {
      const storedTopic = window.localStorage.getItem('atlas.lesson.topic')
      const storedModuleSearch = window.localStorage.getItem('atlas.lesson.moduleSearch')
      const storedLessonType = window.localStorage.getItem('atlas.lesson.lessonTypeFilter')
      const storedLastModule = window.localStorage.getItem('atlas.lesson.lastModuleId')
      const storedAdvancedTools = window.localStorage.getItem('atlas.lesson.showAdvancedTools')
      const storedTopOverview = window.localStorage.getItem('atlas.lesson.showTopOverview')
      if (storedTopic) setTopic(storedTopic)
      if (storedModuleSearch) setModuleSearch(storedModuleSearch)
      if (storedLessonType && LESSON_TYPE_FILTERS.includes(storedLessonType)) setLessonTypeFilter(storedLessonType)
      if (storedLastModule) setLastSelectedModuleId(storedLastModule)
      if (storedAdvancedTools !== null) setShowAdvancedTools(storedAdvancedTools === 'true')
      if (storedTopOverview !== null) setShowTopOverview(storedTopOverview === 'true')
    } catch (_) {}
  }, [])
  useEffect(() => {
    try {
      window.localStorage.setItem('atlas.lesson.topic', topic)
    } catch (_) {}
  }, [topic])
  useEffect(() => {
    try {
      window.localStorage.setItem('atlas.lesson.moduleSearch', moduleSearch)
    } catch (_) {}
  }, [moduleSearch])
  useEffect(() => {
    try {
      window.localStorage.setItem('atlas.lesson.lessonTypeFilter', lessonTypeFilter)
    } catch (_) {}
  }, [lessonTypeFilter])
  useEffect(() => {
    try {
      window.localStorage.setItem('atlas.lesson.showAdvancedTools', String(showAdvancedTools))
    } catch (_) {}
  }, [showAdvancedTools])
  useEffect(() => {
    try {
      window.localStorage.setItem('atlas.lesson.showTopOverview', String(showTopOverview))
    } catch (_) {}
  }, [showTopOverview])
  useEffect(() => {
    if (!activeTrack?.id) return
    setLastSelectedModuleId(activeTrack.id)
    try {
      window.localStorage.setItem('atlas.lesson.lastModuleId', activeTrack.id)
    } catch (_) {}
  }, [activeTrack?.id])
  const loadState = async (refresh = false) => {
    try {
      const s = loadSharedState ? await loadSharedState(refresh === true) : await api('/atlas/status')
      setAtlasState(s)
      setStateError('')
      if (s?.active_module) {
        setActiveTrack(normalizeModuleTrack(s.active_module))
      }
      if (Array.isArray(s?.available_modules) && s.available_modules.length) {
        setModuleCatalog(s.available_modules.map(normalizeModuleTrack))
      }
      if (!workspace && s.current_exercise?.starter_response) {
        setCode(current => current.trim() ? current : s.current_exercise.starter_response)
      } else if (!workspace && s.current_exercise?.starter_files) {
        const files = s.current_exercise.starter_files
        const first = Object.values(files)[0] || ''
        setCode(current => current.trim() ? current : first)
      }
    } catch (error) {
      setStateError(error instanceof Error ? error.message : 'Could not load lesson state.')
    }
  }
  const loadLibrary = async () => {
    try {
      const lib = await api('/atlas/library')
      if (!Array.isArray(lib?.modules)) throw new Error('The saved lesson library returned an invalid response.')
      setAtlasLibrary(lib)
      setLibraryError('')
    } catch (cause) {
      setLibraryError(cause instanceof Error ? cause.message : 'Could not load the saved lesson library.')
    }
  }

  const loadUsage = async () => {
    try {
      const usage = await api('/billing/usage/current')
      setBillingUsage(usage)
      setUsageError('')
    } catch (cause) {
      setUsageError(cause instanceof Error ? cause.message : 'Usage is unavailable.')
    }
  }

  useEffect(() => {
    if (!loadSharedState) loadState()
    loadLibrary()
    loadUsage()
  }, [])
  useEffect(() => { if (isMobile) setSidebarCollapsed(true) }, [isMobile])
  const loadModules = () => {
    api('/atlas/modules').then((res) => {
      if (!Array.isArray(res?.modules)) throw new Error('The module catalog returned an invalid response.')
      if (Array.isArray(res?.modules) && res.modules.length) {
        setModuleCatalog(res.modules.map(normalizeModuleTrack))
      }
      if (res?.active_module) {
        setActiveTrack(normalizeModuleTrack(res.active_module))
      }
      setModuleError('')
    }).catch(cause => setModuleError(cause.message || 'Could not load module catalog.'))
  }
  useEffect(() => { loadModules() }, [])
  const startLesson = async (overrideTopic, moduleTrack = null) => {
    const requestedTopic = (overrideTopic || topic).trim()
    if (!requestedTopic) return
    setLoading(true)
    setResult(null)
    try {
      const res = await api('/atlas/lesson', {
        method: 'POST',
        body: { topic: requestedTopic, module_id: moduleTrack?.id },
      })
      if (moduleTrack) setActiveTrack(normalizeModuleTrack(moduleTrack))
      if (!workspace) { setCode(''); setChecklistState({}) }
      setAtlasState(prev => ({ ...prev, ...res }))
      if (!workspace && res.exercise?.starter_response) {
        setCode(res.exercise.starter_response)
      } else if (!workspace && res.exercise?.starter_files) {
        const first = Object.values(res.exercise.starter_files)[0] || ''
        setCode(first)
      }
      await loadState(true)
      await loadLibrary()
      setSidebarCollapsed(true)
    } catch (e) {
      setResult({ error: e.message })
    } finally {
      setLoading(false)
    }
  }

  const submitCode = async () => {
    if (!code.trim()) return
    setLoading(true)
    try {
      setLessonGate(null)
      const res = await api('/atlas/submit', { method: 'POST', body: { code, response: code } })
      setResult(res.result || res)
      if (loadSharedState) await loadState(true)
    } catch (e) {
      setResult({ error: e.message })
    } finally {
      setLoading(false)
    }
  }

  const nextLesson = async (override = false) => {
    setLoading(true)
    try {
      const res = await api('/atlas/next', { method: 'POST', body: override ? { override: true } : {} })
      if (res?.status === 'gated') {
        setLessonGate(res.gate || null)
        return
      }
      setLessonGate(null)
      if (!workspace) setCode('')
      await loadState(true)
      await loadLibrary()
      setResult(null)
    } catch (error) {
      setResult({ error: error instanceof Error ? error.message : 'Could not advance the lesson.' })
    } finally {
      setLoading(false)
    }
  }

  const exercise        = atlasState?.current_exercise
  const curriculum      = atlasState?.curriculum
  const modules         = curriculum?.modules || []
  const currentLessonId = atlasState?.lesson_id
  const lessonHistory   = Array.isArray(atlasState?.lesson_history) ? atlasState.lesson_history : []
  const totalLessons    = modules.reduce((sum, mod) => sum + (Array.isArray(mod?.lessons) ? mod.lessons.length : 0), 0)
  const lessonOverview = atlasState?.current_lesson?.summary || exercise?.lesson_summary || activeTrack?.summary || ''
  const lessonTeachingPoints = Array.isArray(atlasState?.current_lesson?.teaching_points) ? atlasState.current_lesson.teaching_points : (Array.isArray(exercise?.teaching_points) ? exercise.teaching_points : [])
  const lessonBody = atlasState?.current_lesson?.content || exercise?.lesson_body || ''
  const lessonExamples = Array.isArray(atlasState?.current_lesson?.examples) ? atlasState.current_lesson.examples : (Array.isArray(exercise?.lesson_examples) ? exercise.lesson_examples : [])
  const lessonSource = atlasState?.current_lesson?.content_source || exercise?.lesson_source || ''
  const activeModule    = atlasState?.active_module
  const lessonSourceLabel = formatSourceLabel(lessonSource || atlasState?.curriculum?.source || '')
  const activeTrackNote = activeTrack?.operator_note || ''
  const activeCatalogTrack = useMemo(
    () => moduleCatalog.find(track => track.id === activeTrack?.id) || moduleCatalog.find(track => normalizeSearchValue(track.topic) === normalizeSearchValue(activeTrack?.topic)) || null,
    [moduleCatalog, activeTrack]
  )
  const activeLibraryModule = useMemo(
    () => atlasLibrary?.modules?.find(module => module.module_id === (activeTrack?.id || activeModule?.id || lastSelectedModuleId)) || null,
    [atlasLibrary, activeTrack?.id, activeModule?.id, lastSelectedModuleId]
  )
  const activeLibraryProgress = useMemo(() => {
    const lessonCount = Array.isArray(activeLibraryModule?.lessons) ? activeLibraryModule.lessons.length : 0
    const persistedCount = Array.isArray(activeLibraryModule?.lessons)
      ? activeLibraryModule.lessons.filter(lesson => lesson.persisted).length
      : 0
    const completedCount = Array.isArray(activeLibraryModule?.lessons)
      ? activeLibraryModule.lessons.filter(lesson => lesson.completed).length
      : 0
    return { lessonCount, persistedCount, completedCount }
  }, [activeLibraryModule])

  // Derive lesson type and adaptive UI config
  const detectedLessonType = useMemo(() => detectLessonType(
    exercise?.lesson_type || atlasState?.current_lesson?.lesson_type || exercise?.title || topic,
    activeTrack || FALLBACK_MODULE_TRACKS.find(t => t.topic === topic)
  ), [exercise, topic, activeTrack])
  const submissionMode = exercise?.submission_mode || (detectedLessonType === 'code' ? 'code' : 'text')
  const typeConfig = LESSON_TYPE_CONFIG[detectedLessonType] || LESSON_TYPE_CONFIG.knowledge

  // Filtered catalog by category/search/type
  const filteredCatalog = useMemo(() => {
    const search = normalizeSearchValue(moduleSearch)
    return moduleCatalog
      .filter(track => !categoryFilter || track.category === categoryFilter)
      .filter(track => lessonTypeFilter === 'all' || normalizeSearchValue(track.lessonType || track.lesson_type) === lessonTypeFilter)
      .filter(track => {
        if (!search) return true
        return [track.label, track.topic, track.summary, track.category, track.lessonType]
          .map(normalizeSearchValue)
          .some(value => value.includes(search))
      })
      .slice()
      .sort((left, right) => {
        const leftFeatured = FEATURED_MODULE_IDS.includes(left.id) ? 0 : 1
        const rightFeatured = FEATURED_MODULE_IDS.includes(right.id) ? 0 : 1
        if (leftFeatured !== rightFeatured) return leftFeatured - rightFeatured
        return String(left.label || '').localeCompare(String(right.label || ''))
      })
  }, [moduleCatalog, categoryFilter, lessonTypeFilter, moduleSearch])
  const featuredTracks = useMemo(
    () => moduleCatalog.filter(track => FEATURED_MODULE_IDS.includes(track.id)).slice(0, 4),
    [moduleCatalog]
  )
  const featuredShortcut = activeTrack || featuredTracks[0] || null
  const moduleDiscoveryCount = moduleCatalog.length
  const filteredDiscoveryCount = filteredCatalog.length
  const billingWarning = getBillingWarningState(billingUsage)
  const outcomeSummary = useMemo(() => {
    const feedback = result?.adaptive_feedback || atlasState?.learner_context || {}
    const mastery = Number.isFinite(Number(feedback.mastery))
      ? Number(feedback.mastery)
      : Number.isFinite(Number(feedback.score))
        ? Number(feedback.score)
        : Number.isFinite(Number(feedback.progress))
          ? Number(feedback.progress)
          : 0
    const recommendedDifficulty = feedback.recommended_difficulty || atlasState?.learner_context?.recommended_difficulty || 'steady'
    const focusAreas = Array.isArray(feedback.focus_areas)
      ? feedback.focus_areas
      : Array.isArray(atlasState?.learner_context?.weakest_concepts)
        ? atlasState.learner_context.weakest_concepts.slice(0, 3).map(item => item.concept || item.name || item.label).filter(Boolean)
        : []
    return { mastery, recommendedDifficulty, focusAreas }
  }, [result, atlasState?.learner_context])

  const inferredJourneyStage = useMemo(() => {
    if (!exercise) return 'start'
    if (result?.passed || result?.adaptive_feedback) return 'check'
    if (String(code || '').trim()) return 'practice'
    return 'start'
  }, [exercise, result?.passed, result?.adaptive_feedback, code])

  const currentJourneyStage = journeyStageOverride || inferredJourneyStage
  const journeyProgress = {
    start: 0.2,
    practice: 0.45,
    check: 0.72,
    reflect: 0.88,
    next: 1,
  }[currentJourneyStage] || 0.2

  const toggleModule = (id) => setExpandedModules(prev => ({ ...prev, [id]: !prev[id] }))
  const moduleProgress = (mod) => {
    const lessonsList = Array.isArray(mod?.lessons) ? mod.lessons : []
    const total = lessonsList.length
    const completed = lessonsList.filter(lesson => lesson.completed).length
    const currentIndex = lessonsList.findIndex(lesson => lesson.lesson_id === currentLessonId)
    const currentLabel = currentIndex >= 0 ? `Lesson ${currentIndex + 1} of ${total}` : `${completed} of ${total} complete`
    return { total, completed, currentIndex, currentLabel }
  }

  // Checklist items parsed from exercise prompt
  const checklistItems = useMemo(() => {
    if (!exercise?.prompt) return []
    return exercise.prompt
      .split(/\n/)
      .map(l => l.replace(/^[-•*\d+\.\s]+/, '').trim())
      .filter(l => l.length > 5 && l.length < 200)
      .slice(0, 12)
  }, [exercise?.prompt])

  return (
    <div className={`page-enter atlas-lessons-page ${embedded ? 'atlas-lessons-embedded' : ''}`} data-reading-size={readingSize} data-reading-spacing={spaciousReading ? 'spacious' : 'standard'} style={{ padding: embedded ? 12 : 24, display: 'flex', flexDirection: 'column', height: '100%', minHeight: 0, overflow: 'hidden' }}>
      {stateError && <div role="alert" style={{ color: '#fca5a5', fontSize: '0.78rem', marginBottom: 8 }}>{stateError} <button onClick={loadState}>Retry</button></div>}
      {libraryError && <div role="alert">Saved lesson library unavailable: {libraryError} <button onClick={loadLibrary}>Retry lesson library</button></div>}
      {moduleError && <div role="alert">Module catalog unavailable: {moduleError} <button onClick={loadModules}>Retry module catalog</button></div>}
      {usageError && <div role="status">Usage could not be checked. No credit balance is assumed. <button onClick={loadUsage}>Retry usage</button></div>}
      <nav className="atlas-lesson-toolbar" aria-label="Lesson controls">
        <button type="button" aria-expanded={!sidebarCollapsed && !focusedReading} onClick={() => { setFocusedReading(false); setSidebarCollapsed(value => !value) }}>
          {isMobile && !sidebarCollapsed && !focusedReading ? 'Back to lesson' : 'Modules'}
        </button>
        {exercise && (!isMobile || sidebarCollapsed || focusedReading) && <>
          <button type="button" onClick={() => { setSidebarCollapsed(true); jumpToLesson() }}>Read</button>
          <button type="button" onClick={() => { setSidebarCollapsed(true); jumpToPractice() }}>Practice</button>
        </>}
        <button ref={readingOptionsButton} type="button" aria-expanded={showSettings} onClick={() => setShowSettings(value => !value)}>Reading options</button>
      </nav>
      <div hidden={!showSettings} className="atlas-reading-options">
        <label>Text size <select value={readingSize} onChange={event => setReadingSize(event.target.value)}>
          <option value="standard">Standard</option><option value="comfortable">Comfortable</option><option value="large">Large</option>
        </select></label>
        <label><input type="checkbox" checked={spaciousReading} onChange={event => setSpaciousReading(event.target.checked)} /> More line spacing</label>
        <button type="button" aria-pressed={focusedReading} onClick={() => {
          setFocusedReading(value => !value)
          setSidebarCollapsed(true)
          setShowSettings(false)
          readingOptionsButton.current?.focus()
        }}>{focusedReading ? 'Exit focused reading' : 'Focus reading'}</button>
      </div>
      <div hidden={embedded && !showSettings}>
      {/* Hero header */}
      <div style={{ marginBottom: 14, flexShrink: 0, display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
        <div>
          <h1 style={{ fontSize: '1.1rem', fontWeight: 700, display: 'flex', alignItems: 'center', gap: 8, margin: 0 }}>
            <GraduationCap size={20} color="var(--photon)" /> {embedded ? 'Lesson & practice' : 'Lessons'}
          </h1>
          <p style={{ fontSize: '0.78rem', color: 'var(--txt-sec)', margin: '4px 0 0' }}>
            Interactive operator curriculum · ATLAS-powered tutor
          </p>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
          {/* Adaptive UI toggle */}
          <button
            onClick={() => setAdaptiveUI(a => !a)}
            title="Adaptive Exercise UI morphs the exercise area to match the lesson type"
            style={{
              display: 'flex', alignItems: 'center', gap: 7,
              padding: '6px 12px', borderRadius: 8,
              border: `1px solid ${adaptiveUI ? 'rgba(var(--mm-color-agent-rgb),0.5)' : 'var(--border)'}`,
              background: adaptiveUI ? 'rgba(var(--mm-color-agent-rgb),0.12)' : 'rgba(255,255,255,0.04)',
              color: adaptiveUI ? 'var(--mm-color-agent-default)' : 'var(--txt-sec)',
              fontSize: '0.75rem', fontWeight: 600, cursor: 'pointer', transition: 'all 0.2s'
            }}
          >
            <Wand2 size={13} />
            Adaptive UI
            <span style={{ fontSize: '0.64rem', padding: '1px 6px', borderRadius: 4, background: adaptiveUI ? 'rgba(var(--mm-color-agent-rgb),0.25)' : 'rgba(255,255,255,0.08)', color: adaptiveUI ? 'var(--mm-color-agent-default)' : 'var(--txt-mut)' }}>
              {adaptiveUI ? 'ON' : 'OFF'}
            </span>
          </button>
          {activeTrack && (
            <div style={{ padding: '5px 12px', borderRadius: 999, background: 'rgba(var(--mm-color-system-rgb),0.1)', border: '1px solid rgba(var(--mm-color-system-rgb),0.3)', fontSize: '0.72rem', color: 'var(--mm-color-system-default)', fontWeight: 600 }}>
              {activeTrack.icon} {activeTrack.label}
            </div>
          )}
          {activeLibraryProgress.lessonCount > 0 && (
            <div style={{ padding: '5px 12px', borderRadius: 999, background: 'rgba(var(--mm-color-agent-rgb),0.08)', border: '1px solid rgba(var(--mm-color-agent-rgb),0.24)', fontSize: '0.72rem', color: 'var(--mm-color-agent-default)', fontWeight: 600 }}>
              {activeLibraryProgress.persistedCount}/{activeLibraryProgress.lessonCount} saved
            </div>
          )}
          {setPage && (
            <button onClick={() => setPage('atlas')}
              style={{ display: 'flex', alignItems: 'center', gap: 6, padding: '6px 12px', borderRadius: 8, border: '1px solid rgba(var(--mm-color-agent-rgb),0.3)', background: 'rgba(var(--mm-color-agent-rgb),0.08)', color: 'var(--mm-color-agent-default)', fontWeight: 600, fontSize: '0.78rem', cursor: 'pointer' }}>
              <ExternalLink size={13} /> Full ATLAS Tutor
            </button>
          )}
        </div>
      </div>
      </div>

      {billingWarning.show && (
        <div className="glass-card-solid" style={{ padding: '12px 14px', marginBottom: 14, border: `1px solid color-mix(in srgb, ${billingWarning.color} 33.33%, transparent)`, background: `color-mix(in srgb, ${billingWarning.color} 7.84%, transparent)` }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <AlertTriangle size={15} color={billingWarning.color} />
              <span style={{ fontSize: '0.76rem', color: billingWarning.color, fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.08em' }}>
                Usage warning
              </span>
            </div>
            <span style={{ fontSize: '0.72rem', color: 'var(--txt-sec)', fontFamily: 'JetBrains Mono,monospace' }}>
              {billingWarning.percentUsed}% used
            </span>
          </div>
          <p style={{ margin: '8px 0 0', color: 'var(--txt-pri)', fontSize: '0.78rem', lineHeight: 1.45 }}>
            {billingWarning.text}
          </p>
        </div>
      )}

      {(result?.error || (outcomeSummary.mastery > 0) || (result && !result.error)) && (
        <div className="glass-card-solid" style={{ padding: 14, marginBottom: 14, borderLeft: result?.error ? '3px solid #f87171' : '3px solid rgba(var(--mm-color-system-rgb),0.8)' }}>
          {result?.error ? (
            <div style={{ fontSize: '0.8rem', color: '#fca5a5', fontWeight: 600 }}>Lesson action failed: {result.error}</div>
          ) : (
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
              <div>
                <div style={{ fontSize: '0.72rem', textTransform: 'uppercase', letterSpacing: '0.12em', color: 'var(--txt-sec)' }}>Learning outcome</div>
                <div style={{ marginTop: 4, fontSize: '0.9rem', fontWeight: 700, color: 'var(--txt-pri)' }}>
                  {Math.round(outcomeSummary.mastery || 0)}% mastery signal · {outcomeSummary.recommendedDifficulty} pace
                </div>
              </div>
              {outcomeSummary.focusAreas.length > 0 && (
                <div style={{ fontSize: '0.74rem', color: 'var(--txt-sec)' }}>
                  Focus next: {outcomeSummary.focusAreas.slice(0, 2).join(' · ')}
                </div>
              )}
            </div>
          )}
        </div>
      )}

      <div hidden={embedded && !showSettings}>
      <div className="glass-card-solid" style={{ padding: 10, marginBottom: 12, display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <button
            onClick={() => setShowTopOverview(v => !v)}
            style={{ display: 'flex', alignItems: 'center', gap: 6, padding: '5px 9px', borderRadius: 8, border: '1px solid var(--border)', background: 'rgba(255,255,255,0.04)', color: 'var(--txt-sec)', fontSize: '0.72rem', cursor: 'pointer' }}
            title={showTopOverview ? 'Hide overview banners' : 'Show overview banners'}
          >
            {showTopOverview ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
            {showTopOverview ? 'Hide overview' : 'Show overview'}
          </button>
          <span style={{ fontSize: '0.72rem', color: 'var(--txt-mut)' }}>
            Lesson workspace is {showTopOverview ? 'expanded with context' : 'prioritized'}
          </span>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
          <span style={{ padding: '4px 8px', borderRadius: 999, border: '1px solid rgba(77,166,255,0.25)', color: 'var(--photon)', fontSize: '0.68rem' }}>
            Ready {featuredTracks.length || '0'}
          </span>
          <span style={{ padding: '4px 8px', borderRadius: 999, border: '1px solid rgba(var(--mm-color-agent-rgb),0.25)', color: 'var(--mm-color-agent-default)', fontSize: '0.68rem' }}>
            Mode {typeConfig.label}
          </span>
          <span style={{ padding: '4px 8px', borderRadius: 999, border: '1px solid rgba(var(--mm-color-system-rgb),0.25)', color: 'var(--mm-color-system-default)', fontSize: '0.68rem' }}>
            Next {activeTrack ? 'Continue' : 'Choose'}
          </span>
        </div>
      </div>

      {showTopOverview && (
      <>
      <div className="glass-card-solid" style={{ padding: 16, marginBottom: 14, display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 16, flexWrap: 'wrap' }}>
        <div style={{ maxWidth: 620 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6, color: 'var(--photon)', fontSize: '0.68rem', fontWeight: 700, letterSpacing: '0.14em', textTransform: 'uppercase' }}>
            <Sparkles size={12} /> Learning Stride
          </div>
          <h2 style={{ margin: 0, fontSize: '1.12rem', lineHeight: 1.2, letterSpacing: '-0.02em' }}>Build a steady, elevated learning rhythm.</h2>
          <p style={{ margin: '6px 0 0', color: 'var(--txt-sec)', lineHeight: 1.6, fontSize: '0.8rem' }}>
            Pick a module, follow the ATLAS flow, and keep each lesson focused on one tangible win instead of broad content churn.
          </p>
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(120px,1fr))', gap: 10, minWidth: 280, flex: 1 }}>
          <div style={{ padding: '10px 12px', borderRadius: 10, border: '1px solid rgba(77,166,255,0.18)', background: 'rgba(77,166,255,0.06)' }}>
            <div style={{ fontSize: '0.62rem', letterSpacing: '0.12em', textTransform: 'uppercase', color: 'var(--txt-mut)' }}>Ready</div>
            <div style={{ marginTop: 6, fontSize: '0.9rem', fontWeight: 700, color: 'var(--txt-pri)' }}>{featuredTracks.length || '0'} picks</div>
          </div>
          <div style={{ padding: '10px 12px', borderRadius: 10, border: '1px solid rgba(var(--mm-color-agent-rgb),0.18)', background: 'rgba(var(--mm-color-agent-rgb),0.06)' }}>
            <div style={{ fontSize: '0.62rem', letterSpacing: '0.12em', textTransform: 'uppercase', color: 'var(--txt-mut)' }}>Mode</div>
            <div style={{ marginTop: 6, fontSize: '0.9rem', fontWeight: 700, color: 'var(--txt-pri)' }}>{typeConfig.label}</div>
          </div>
          <div style={{ padding: '10px 12px', borderRadius: 10, border: '1px solid rgba(var(--mm-color-system-rgb),0.18)', background: 'rgba(var(--mm-color-system-rgb),0.06)' }}>
            <div style={{ fontSize: '0.62rem', letterSpacing: '0.12em', textTransform: 'uppercase', color: 'var(--txt-mut)' }}>Next step</div>
            <div style={{ marginTop: 6, fontSize: '0.9rem', fontWeight: 700, color: 'var(--txt-pri)' }}>{activeTrack ? 'Continue' : 'Choose a track'}</div>
          </div>
        </div>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(220px,1fr))', gap: 12, marginBottom: 14 }}>
        <div className="glass-card-solid" style={{ padding: 16 }}>
          <div style={{ fontSize: '0.65rem', textTransform: 'uppercase', letterSpacing: '0.12em', color: 'var(--txt-mut)', marginBottom: 8 }}>Sprint focus</div>
          <div style={{ fontSize: '1.05rem', fontWeight: 700, color: 'var(--txt-pri)' }}>{featuredShortcut ? featuredShortcut.label : 'Pick a module'}</div>
          <div style={{ marginTop: 6, color: 'var(--txt-sec)', fontSize: '0.75rem', lineHeight: 1.5 }}>
            {featuredShortcut ? (featuredShortcut.summary || 'A deep, focused learning loop is the best way to keep momentum high.') : 'Start with a module that matches your current learning goal and lock in one win.'}
          </div>
        </div>
        <div className="glass-card-solid" style={{ padding: 16 }}>
          <div style={{ fontSize: '0.65rem', textTransform: 'uppercase', letterSpacing: '0.12em', color: 'var(--txt-mut)', marginBottom: 8 }}>Operator cue</div>
          <div style={{ fontSize: '1.05rem', fontWeight: 700, color: 'var(--txt-pri)' }}>{activeTrack ? 'Continue the current path' : 'Choose your track'}</div>
          <div style={{ marginTop: 6, color: 'var(--txt-sec)', fontSize: '0.75rem', lineHeight: 1.5 }}>
            {activeTrack ? `${activeTrack.icon || '✨'} ${activeTrack.summary || 'Keep the lesson moving and close the next loop.'}` : 'The fastest path is a small, deliberate learning loop rather than a broad browse.'}
          </div>
        </div>
        <div className="glass-card-solid" style={{ padding: 16 }}>
          <div style={{ fontSize: '0.65rem', textTransform: 'uppercase', letterSpacing: '0.12em', color: 'var(--txt-mut)', marginBottom: 8 }}>High-trust motion</div>
          <div style={{ fontSize: '1.05rem', fontWeight: 700, color: 'var(--txt-pri)' }}>{moduleDiscoveryCount} catalog tracks</div>
          <div style={{ marginTop: 6, color: 'var(--txt-sec)', fontSize: '0.75rem', lineHeight: 1.5 }}>
            Follow one high-signal module and turn the lesson output into a repeatable learning ritual.
          </div>
        </div>
      </div>
      </>
      )}
      </div>

      <div className="atlas-lesson-layout" style={{ flex: 1, display: 'flex', gap: 16, minHeight: 0 }}>
        {/* Mobile: floating module button when sidebar is collapsed */}
        {/* Left sidebar */}
        <div className="atlas-lesson-sidebar" hidden={focusedReading || sidebarCollapsed} style={{ width: isMobile ? '100%' : 240, flexShrink: 0, display: 'flex', flexDirection: 'column', gap: 10, overflow: 'hidden' }}>
          <button onClick={() => setSidebarCollapsed(c => !c)} title={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            style={{ width: '100%', padding: '6px', borderRadius: 8, border: '1px solid var(--border)', background: 'rgba(255,255,255,0.04)', color: 'var(--txt-sec)', cursor: 'pointer', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
            <ChevronRight size={14} style={{ transform: sidebarCollapsed ? 'none' : 'rotate(180deg)', transition: 'transform 0.2s' }} />
          </button>

          {!sidebarCollapsed && (
            <div style={{ overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 10, flex: 1 }}>
              {/* Quick start input */}
              <div className="glass-card-solid" style={{ padding: 14 }}>
                <p style={{ fontSize: '0.68rem', textTransform: 'uppercase', letterSpacing: '0.16em', color: 'var(--txt-sec)', marginBottom: 10, fontWeight: 600 }}>Quick Start</p>
                <input
                  value={topic}
                  onChange={e => setTopic(e.target.value)}
                  onKeyDown={e => e.key === 'Enter' && startLesson()}
                  placeholder="e.g. Python for loops"
                  style={{ width: '100%', padding: '8px 10px', borderRadius: 8, border: '1px solid var(--border)', background: 'rgba(var(--mm-color-system-rgb),0.04)', color: 'var(--txt-pri)', fontSize: '0.8rem', outline: 'none', marginBottom: 8, boxSizing: 'border-box' }}
                />
                <button onClick={() => startLesson()} disabled={loading || !topic.trim()}
                  style={{ width: '100%', padding: '8px', borderRadius: 8, border: 'none', background: 'var(--mm-color-action-primary)', color: '#050608', fontWeight: 700, fontSize: '0.8rem', cursor: 'pointer', opacity: (loading || !topic.trim()) ? 0.5 : 1 }}>
                  {loading ? 'Loading…' : 'Start Lesson'}
                </button>
                <div style={{ marginTop: 10, display: 'grid', gap: 8 }}>
                  <input
                    value={moduleSearch}
                    onChange={e => setModuleSearch(e.target.value)}
                    placeholder="Search module tracks"
                    style={{ width: '100%', padding: '8px 10px', borderRadius: 8, border: '1px solid var(--border)', background: 'rgba(255,255,255,0.03)', color: 'var(--txt-pri)', fontSize: '0.76rem', outline: 'none', boxSizing: 'border-box' }}
                  />
                  <button
                    onClick={() => setShowAdvancedTools(v => !v)}
                    style={{
                      display: 'flex', alignItems: 'center', justifyContent: 'space-between', width: '100%',
                      padding: '6px 8px', borderRadius: 8, border: '1px solid var(--border)',
                      background: 'rgba(255,255,255,0.02)', color: 'var(--txt-sec)', fontSize: '0.68rem', fontWeight: 700,
                      cursor: 'pointer', textTransform: 'uppercase', letterSpacing: '0.08em'
                    }}
                  >
                    <span>Advanced filters</span>
                    <span>{showAdvancedTools ? 'Hide' : 'Show'}</span>
                  </button>
                  {showAdvancedTools && (
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
                      {LESSON_TYPE_FILTERS.map(type => (
                        <button
                          key={type}
                          onClick={() => setLessonTypeFilter(type)}
                          style={{
                            padding: '3px 8px',
                            borderRadius: 999,
                            border: `1px solid ${lessonTypeFilter === type ? 'var(--photon)' : 'var(--border)'}`,
                            background: lessonTypeFilter === type ? 'rgba(var(--mm-color-system-rgb),0.1)' : 'transparent',
                            color: lessonTypeFilter === type ? 'var(--photon)' : 'var(--txt-mut)',
                            fontSize: '0.63rem',
                            fontWeight: 600,
                            cursor: 'pointer',
                          }}
                        >
                          {type === 'all' ? 'All types' : type}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              </div>

              {/* Curriculum tree — clickable lessons */}
              {modules.length > 0 && (
                <div className="glass-card-solid" style={{ padding: 14 }}>
                  <p style={{ fontSize: '0.68rem', textTransform: 'uppercase', letterSpacing: '0.16em', color: 'var(--txt-sec)', marginBottom: 10, fontWeight: 600 }}>Curriculum</p>
                  {modules.map((mod, mi) => {
                    const modId = mod.id || `mod-${mi}`
                    const isExpanded = expandedModules[modId] !== false // default expanded
                    return (
                      <div key={modId} style={{ marginBottom: 10 }}>
                        <button onClick={() => toggleModule(modId)}
                          style={{ width: '100%', display: 'flex', alignItems: 'center', justifyContent: 'space-between', background: 'none', border: 'none', cursor: 'pointer', padding: '4px 0', marginBottom: 4 }}>
                          <span style={{ fontSize: '0.76rem', fontWeight: 700, color: 'var(--txt-pri)', textAlign: 'left' }}>{mod.title || mod.module_title || `Module ${mi+1}`}</span>
                          {isExpanded ? <ChevronUp size={12} color="var(--txt-mut)" /> : <ChevronDown size={12} color="var(--txt-mut)" />}
                        </button>
                        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, marginBottom: 4 }}>
                          <span style={{ fontSize: '0.64rem', color: 'var(--txt-mut)' }}>{moduleProgress(mod).currentLabel}</span>
                          <span style={{ fontSize: '0.64rem', color: 'var(--txt-mut)' }}>{moduleProgress(mod).completed}/{moduleProgress(mod).total} complete</span>
                        </div>
                        <div style={{ height: 4, borderRadius: 999, background: 'rgba(255,255,255,0.05)', overflow: 'hidden', marginBottom: 8 }}>
                          <div
                            style={{
                              height: '100%',
                              width: `${moduleProgress(mod).total ? Math.round((moduleProgress(mod).completed / moduleProgress(mod).total) * 100) : 0}%`,
                              background: 'var(--mm-color-action-primary)',
                            }}
                          />
                        </div>
                        {isExpanded && (mod.lessons || []).map((lesson, li) => {
                          const isCurrent = lesson.lesson_id === currentLessonId
                          const isDone = lesson.completed
                          return (
                            <button
                              key={lesson.lesson_id || li}
                              onClick={() => startLesson(lesson.title || lesson.lesson_title || lesson.topic, activeTrack || atlasState?.active_module || null)}
                              disabled={loading}
                              style={{
                                display: 'flex', alignItems: 'center', gap: 8, width: '100%', textAlign: 'left',
                                padding: '7px 10px', borderRadius: 6, marginBottom: 2, cursor: 'pointer', border: 'none',
                                background: isCurrent ? 'rgba(77,166,255,0.12)' : 'transparent',
                                borderLeft: `2px solid ${isCurrent ? 'var(--photon)' : 'transparent'}`,
                                transition: 'all 0.15s',
                              }}
                            >
                              {isDone ? <CheckCircle2 size={12} color="#22c55e" style={{ flexShrink: 0 }} /> : <Circle size={12} color="var(--txt-mut)" style={{ flexShrink: 0 }} />}
                              <span style={{ fontSize: '0.75rem', color: isCurrent ? 'var(--photon)' : 'var(--txt-sec)', fontWeight: isCurrent ? 700 : 400, lineHeight: 1.3 }}>
                                {lesson.title || lesson.lesson_title || `Lesson ${li+1}`}
                              </span>
                            </button>
                          )
                        })}
                      </div>
                    )
                  })}
                </div>
              )}

              {/* Module tracks — grouped by category */}
              <div className="glass-card-solid" style={{ padding: 14 }}>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 10 }}>
                  <p style={{ fontSize: '0.68rem', textTransform: 'uppercase', letterSpacing: '0.16em', color: 'var(--txt-sec)', fontWeight: 600, margin: 0 }}>Module Tracks</p>
                  <span style={{ fontSize: '0.66rem', color: 'var(--txt-mut)' }}>{filteredDiscoveryCount}/{moduleDiscoveryCount} topics</span>
                </div>
                {featuredTracks.length > 0 && (
                  <div style={{ marginBottom: 10 }}>
                    <p style={{ fontSize: '0.64rem', textTransform: 'uppercase', letterSpacing: '0.14em', color: 'var(--txt-sec)', margin: '0 0 6px', fontWeight: 700 }}>Featured</p>
                    <div style={{ display: 'grid', gap: 6 }}>
                      {featuredTracks.map(track => {
                        const isActive = activeTrack?.id === track.id
                        return (
                          <button
                            key={`featured-${track.id}`}
                            onClick={() => { setTopic(track.topic); startLesson(track.topic, track) }}
                            disabled={loading}
                            style={{
                              width: '100%',
                              textAlign: 'left',
                              padding: '8px 10px',
                              borderRadius: 8,
                              border: `1px solid ${isActive ? 'rgba(var(--mm-color-system-rgb),0.35)' : 'var(--border)'}`,
                              background: isActive ? 'rgba(var(--mm-color-system-rgb),0.08)' : 'rgba(255,255,255,0.03)',
                              cursor: 'pointer',
                              opacity: loading ? 0.6 : 1,
                            }}
                          >
                            <div style={{ fontSize: '0.74rem', fontWeight: 700, color: isActive ? 'var(--mm-color-system-default)' : 'var(--txt-pri)', marginBottom: 2, display: 'flex', alignItems: 'center', gap: 6 }}>
                              <span>{track.icon}</span>
                              {track.label}
                              {isActive && <Flame size={11} color="var(--mm-color-system-default)" />}
                            </div>
                            <div style={{ fontSize: '0.64rem', color: 'var(--txt-mut)', lineHeight: 1.45 }}>
                              {track.summary}
                            </div>
                          </button>
                        )
                      })}
                    </div>
                  </div>
                )}
                {/* Category filter pills */}
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4, marginBottom: 10 }}>
                  <button onClick={() => setCategoryFilter(null)}
                    style={{ padding: '3px 8px', borderRadius: 999, border: `1px solid ${!categoryFilter ? 'var(--photon)' : 'var(--border)'}`, background: !categoryFilter ? 'rgba(var(--mm-color-system-rgb),0.1)' : 'transparent', color: !categoryFilter ? 'var(--photon)' : 'var(--txt-mut)', fontSize: '0.64rem', cursor: 'pointer', fontWeight: 600 }}>
                    All
                  </button>
                  {CATEGORIES.map(cat => (
                    <button key={cat} onClick={() => setCategoryFilter(cat === categoryFilter ? null : cat)}
                      style={{ padding: '3px 8px', borderRadius: 999, border: `1px solid ${categoryFilter === cat ? 'var(--photon)' : 'var(--border)'}`, background: categoryFilter === cat ? 'rgba(var(--mm-color-system-rgb),0.1)' : 'transparent', color: categoryFilter === cat ? 'var(--photon)' : 'var(--txt-mut)', fontSize: '0.64rem', cursor: 'pointer', fontWeight: 600 }}>
                      {CATEGORY_ICONS[cat]} {cat}
                    </button>
                  ))}
                </div>
                <div style={{ display: 'grid', gap: 5 }}>
                  {filteredCatalog.map((track) => {
                    const isActive = activeTrack?.id === track.id
                    return (
                      <button
                        key={track.id || track.label}
                        onClick={() => { setTopic(track.topic); startLesson(track.topic, track) }}
                        disabled={loading}
                        style={{
                          width: '100%', textAlign: 'left', padding: '8px 10px', borderRadius: 8,
                          border: `1px solid ${isActive ? 'rgba(var(--mm-color-system-rgb),0.35)' : 'var(--border)'}`,
                          background: isActive ? 'rgba(var(--mm-color-system-rgb),0.08)' : 'rgba(255,255,255,0.03)',
                          cursor: 'pointer', opacity: loading ? 0.6 : 1, transition: 'all 0.15s',
                        }}
                      >
                        <div style={{ fontWeight: 600, color: isActive ? 'var(--mm-color-system-default)' : 'var(--txt-pri)', marginBottom: 2, fontSize: '0.74rem', display: 'flex', alignItems: 'center', gap: 6 }}>
                          <span>{track.icon}</span>
                          {track.label}
                          {isActive && <Flame size={11} color="var(--mm-color-system-default)" />}
                        </div>
                        {track.summary && (
                          <div style={{ fontSize: '0.66rem', color: 'var(--txt-mut)', lineHeight: 1.4 }}>
                            {track.summary}
                          </div>
                        )}
                      </button>
                    )
                  })}
                </div>
              </div>

              <div className="glass-card-solid" style={{ padding: 14 }}>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 10, gap: 8 }}>
                  <p style={{ fontSize: '0.68rem', textTransform: 'uppercase', letterSpacing: '0.16em', color: 'var(--txt-sec)', fontWeight: 600, margin: 0 }}>Curriculum Library</p>
                  <span style={{ fontSize: '0.66rem', color: 'var(--txt-mut)' }}>
                    {atlasLibrary?.totals ? `${atlasLibrary.totals.persisted_lessons || 0} saved · ${atlasLibrary.totals.lessons || 0} lessons` : 'inspect source state'}
                  </span>
                </div>
                {atlasLibrary?.modules?.length ? (
                  <div style={{ display: 'grid', gap: 8 }}>
                    {atlasLibrary.modules.slice(0, 4).map((module) => (
                      <details key={module.module_id || module.title} style={{ border: '1px solid var(--border)', borderRadius: 8, background: 'rgba(255,255,255,0.03)', padding: '8px 10px' }}>
                        <summary style={{ cursor: 'pointer', listStyle: 'none', display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, fontSize: '0.76rem', color: 'var(--txt-pri)', fontWeight: 600 }}>
                          <span>{module.title}</span>
                          <span style={{ fontSize: '0.64rem', color: 'var(--txt-mut)' }}>{module.persisted_lesson_count || 0}/{module.lesson_count || 0} persisted</span>
                        </summary>
                        <div style={{ display: 'grid', gap: 6, marginTop: 8 }}>
                          {(module.lessons || []).slice(0, 4).map((lesson) => (
                            <div key={lesson.lesson_id || lesson.title} style={{ padding: '8px 10px', borderRadius: 8, border: '1px solid var(--border)', background: 'rgba(0,0,0,0.12)' }}>
                              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, marginBottom: 4 }}>
                                <span style={{ fontSize: '0.74rem', color: 'var(--txt-pri)', fontWeight: 600 }}>{lesson.title}</span>
                                <span style={{ fontSize: '0.62rem', color: lesson.persisted ? 'var(--mm-color-system-default)' : 'var(--txt-mut)' }}>
                                  {lesson.persisted ? `${lesson.chunk_count} chunks saved` : 'not saved yet'}
                                </span>
                              </div>
                              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, fontSize: '0.62rem', color: 'var(--txt-mut)' }}>
                                <span>source: {lesson.source}</span>
                                <span>• {lesson.lesson_type}</span>
                                <span>• {lesson.teaching_point_count || 0} teaching points</span>
                                <span>• {lesson.example_count || 0} examples</span>
                              </div>
                            </div>
                          ))}
                        </div>
                      </details>
                    ))}
                  </div>
                ) : (
                  <p style={{ fontSize: '0.74rem', color: 'var(--txt-mut)', margin: 0, lineHeight: 1.6 }}>
                    No curriculum snapshot is loaded yet. Start a lesson to inspect what content was generated, reused, and persisted for RAG.
                  </p>
                )}
              </div>
            </div>
          )}
        </div>

        {/* Main content area */}
        <div ref={lessonScroll} className="atlas-lesson-scroll" aria-label="Lesson reading area" tabIndex={0} hidden={isMobile && !sidebarCollapsed && !focusedReading} style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: 12, minWidth: 0, overflowY: 'auto' }}>
          {exercise ? (
            <>
              {(lessonOverview || lessonTeachingPoints.length || lessonBody || lessonExamples.length) && (
                <div className="glass-card-solid" style={{ padding: 18, flexShrink: 0 }}>
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, marginBottom: 14, flexWrap: 'wrap' }}>
                    <div>
                      <h2 style={{ margin: '4px 0 0', fontSize: '1.1rem', color: 'var(--txt-pri)' }}>{atlasState?.current_lesson?.title || 'Current lesson'}</h2>
                    </div>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                      {activeTrack?.label && (
                        <span style={{ fontSize: '0.68rem', color: 'var(--txt-mut)' }}>{activeTrack.icon} {activeTrack.label}</span>
                      )}
                      {lessonSourceLabel && (
                        <span style={{ fontSize: '0.64rem', padding: '2px 8px', borderRadius: 999, border: '1px solid rgba(var(--mm-color-system-rgb),0.25)', background: 'rgba(var(--mm-color-system-rgb),0.08)', color: 'var(--mm-color-system-default)', fontWeight: 600 }}>
                          {lessonSourceLabel}
                        </span>
                      )}
                      {activeLibraryProgress.lessonCount > 0 && (
                        <span style={{ fontSize: '0.64rem', padding: '2px 8px', borderRadius: 999, border: '1px solid rgba(var(--mm-color-agent-rgb),0.24)', background: 'rgba(var(--mm-color-agent-rgb),0.08)', color: 'var(--mm-color-agent-default)', fontWeight: 600 }}>
                          {activeLibraryProgress.persistedCount}/{activeLibraryProgress.lessonCount} saved
                        </span>
                      )}
                      <span style={{ fontSize: '0.64rem', padding: '2px 8px', borderRadius: 999, border: '1px solid rgba(148,163,184,0.24)', background: 'rgba(255,255,255,0.04)', color: 'var(--txt-mut)', fontWeight: 600 }}>
                        {typeConfig.label}
                      </span>
                    </div>
                  </div>

                  <div style={{ display: 'grid', gap: 12 }}>
                    <LessonStudyActions source="lesson" exerciseKey={sharedState?.workspace_recovery?.exercise_key} onRefresh={loadSharedState} onOpenTutor={onOpenTutor}>
                    <div style={{ display: 'grid', gap: 12 }}>
                    {lessonOverview && <div style={{ padding: '12px 14px', borderRadius: 10, background: 'rgba(var(--mm-color-system-rgb),0.06)', border: '1px solid rgba(var(--mm-color-system-rgb),0.22)', display: 'grid', gap: 6 }}>
                      <p style={{ margin: 0, fontSize: '0.94rem', color: 'var(--txt-pri)', lineHeight: 1.7 }}>{lessonOverview}</p>
                    </div>}

                    <div style={{ display: 'grid', gap: 10 }}>
                      {lessonBody && (
                        <LessonContent content={lessonBody} navigation collapsibleNavigation />
                      )}
                      {lessonTeachingPoints.length > 0 && (
                        <ul style={{ margin: 0, paddingLeft: 18, display: 'grid', gap: 6 }}>
                          {lessonTeachingPoints.map((item, index) => (
                            <li key={index} style={{ fontSize: '0.78rem', color: 'var(--txt-sec)', lineHeight: 1.5 }}>{item}</li>
                          ))}
                        </ul>
                      )}
                    </div>

                    {lessonExamples.length > 0 && (
                      <div style={{ display: 'grid', gap: 6 }}>
                        <p style={{ fontSize: '0.66rem', textTransform: 'uppercase', letterSpacing: '0.12em', color: 'var(--txt-sec)', margin: 0, fontWeight: 700 }}>Examples</p>
                        {lessonExamples.map((item, index) => (
                          <div key={index} style={{ fontSize: '0.76rem', color: 'var(--txt-mut)', lineHeight: 1.55, padding: '8px 10px', borderRadius: 8, background: 'rgba(255,255,255,0.03)', border: '1px solid var(--border)' }}>
                            <LessonContent content={item} />
                          </div>
                        ))}
                      </div>
                    )}
                    </div>
                    </LessonStudyActions>

                    <div style={{ padding: '10px 12px', borderRadius: 8, background: 'rgba(var(--mm-color-agent-rgb),0.06)', border: '1px solid rgba(var(--mm-color-agent-rgb),0.22)', display: 'grid', gap: 6 }}>
                      <p style={{ margin: 0, fontSize: '0.66rem', textTransform: 'uppercase', letterSpacing: '0.12em', color: 'var(--mm-color-agent-default)', fontWeight: 700 }}>Feedback loop</p>
                      <p style={{ margin: 0, fontSize: '0.78rem', color: 'var(--txt-pri)', lineHeight: 1.6 }}>
                        Ask ATLAS for clarification before moving into the exercise if anything feels unclear. This keeps the lesson practical and gives learners a chance to resolve confusion before they perform the task.
                      </p>
                    </div>

                    {(activeTrackNote || activeCatalogTrack?.summary) && (
                      <div style={{ padding: '10px 12px', borderRadius: 8, background: 'rgba(0,0,0,0.18)', border: '1px solid var(--border)', display: 'grid', gap: 4 }}>
                        <p style={{ margin: 0, fontSize: '0.64rem', textTransform: 'uppercase', letterSpacing: '0.14em', color: 'var(--txt-sec)', fontWeight: 700 }}>Teaching stance</p>
                        <p style={{ margin: 0, fontSize: '0.76rem', color: 'var(--txt-pri)', lineHeight: 1.6 }}>
                          {activeTrackNote || activeCatalogTrack?.summary}
                        </p>
                      </div>
                    )}
                  </div>
                </div>
              )}

              {/* Exercise card — shows adaptive type badge when enabled */}
              {exercise.generation_warning && <p role="status" style={{ fontSize: '0.78rem', color: 'var(--txt-sec)' }}>{exercise.generation_warning}</p>}
              <div ref={practiceStart} tabIndex={-1} aria-label="Practice exercise" className="glass-card-solid" style={{ padding: 20, borderLeft: `3px solid ${adaptiveUI ? typeConfig.color : 'var(--photon)'}`, flexShrink: 0 }}>
                <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap' }}>
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6 }}>
                      <span style={{ fontSize: '0.66rem', textTransform: 'uppercase', letterSpacing: '0.14em', color: adaptiveUI ? typeConfig.color : 'var(--photon)', fontWeight: 700 }}>Exercise</span>
                      {activeTrack?.label && (
                        <span style={{ fontSize: '0.66rem', color: 'var(--txt-mut)' }}>· {activeTrack.icon} {activeTrack.label}</span>
                      )}
                      {adaptiveUI && (
                        <span style={{ fontSize: '0.62rem', padding: '1px 6px', borderRadius: 4, background: 'rgba(var(--mm-color-agent-rgb),0.15)', color: 'var(--mm-color-agent-default)', fontWeight: 700, border: '1px solid rgba(var(--mm-color-agent-rgb),0.3)' }}>
                          ✦ Adaptive
                        </span>
                      )}
                    </div>
                    <h2 style={{ fontSize: '1rem', fontWeight: 700, marginBottom: 8, color: 'var(--txt-pri)' }}>{exercise.title || 'Untitled Exercise'}</h2>
                    <LessonStudyActions source="exercise" exerciseKey={sharedState?.workspace_recovery?.exercise_key} fallbackText={exercise.prompt || exercise.description} onRefresh={loadSharedState} onOpenTutor={onOpenTutor}>
                      <p style={{ fontSize: '0.85rem', color: 'var(--txt-sec)', lineHeight: 1.65, margin: 0 }}>{exercise.prompt || exercise.description}</p>
                    </LessonStudyActions>
                  </div>
                  <div style={{ display: 'flex', gap: 8, flexShrink: 0 }}>
                    <button onClick={submitCode} disabled={loading}
                      style={{ display: 'flex', alignItems: 'center', gap: 6, padding: '8px 16px', borderRadius: 8, border: 'none', background: 'var(--mm-color-action-primary)', color: '#050608', fontWeight: 700, fontSize: '0.82rem', cursor: 'pointer', opacity: loading ? 0.7 : 1 }}>
                      <Send size={13} /> {loading ? 'Submitting…' : (submissionMode === 'code' ? 'Submit' : 'Submit response')}
                    </button>
                    <button onClick={() => nextLesson(false)} disabled={loading}
                      style={{ display: 'flex', alignItems: 'center', gap: 6, padding: '8px 14px', borderRadius: 8, border: '1px solid var(--border)', background: 'rgba(255,255,255,0.04)', color: 'var(--txt-sec)', fontSize: '0.82rem', cursor: 'pointer', fontWeight: 600 }}>
                      <ChevronRight size={14} /> Next
                    </button>
                  </div>
                </div>

                {lessonGate ? (
                  <div style={{ marginTop: 12 }}>
                    <LessonGateNotice gate={lessonGate} busy={loading} onDismiss={() => setLessonGate(null)} onContinue={() => nextLesson(true)} />
                  </div>
                ) : (result?.stall?.stalled || atlasState?.lesson_stall?.stalled) ? (
                  <div style={{ marginTop: 12 }}>
                    <StallNotice stall={result?.stall?.stalled ? result.stall : atlasState.lesson_stall} />
                  </div>
                ) : null}

                {atlasState?.lesson_manifest ? (
                  <div style={{ marginTop: 12 }}>
                    <LessonManifestCard manifest={atlasState.lesson_manifest} />
                  </div>
                ) : null}

                {exercise.expected_test && (
                  <details style={{ marginTop: 14 }}>
                    <summary style={{ fontSize: '0.76rem', color: 'var(--txt-mut)', cursor: 'pointer' }}>
                      {submissionMode === 'code' ? 'View test scaffold' : 'View evaluation rubric'}
                    </summary>
                    <pre style={{ fontSize: '0.74rem', fontFamily: 'JetBrains Mono,monospace', color: 'var(--txt-sec)', padding: 12, background: 'rgba(0,0,0,0.25)', borderRadius: 8, marginTop: 8, overflowX: 'auto', whiteSpace: 'pre-wrap', border: '1px solid var(--border)' }}>
                      {exercise.expected_test}
                    </pre>
                  </details>
                )}
              </div>

              {/* ── Adaptive Exercise Area ────────────────────────────────── */}
              <div className="glass-card-solid" style={{ padding: 16, flexShrink: 0, borderLeft: adaptiveUI ? `3px solid ${typeConfig.color}` : 'none' }}>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 10 }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    <p style={{ fontSize: '0.72rem', fontWeight: 700, color: 'var(--txt-sec)', textTransform: 'uppercase', letterSpacing: '0.14em', margin: 0 }}>
                      {submissionMode === 'code' ? 'Your Solution' : 'Your Response'}
                    </p>
                    {adaptiveUI && (
                      <span style={{ fontSize: '0.66rem', padding: '2px 8px', borderRadius: 999, background: 'rgba(var(--mm-color-agent-rgb),0.15)', border: '1px solid rgba(var(--mm-color-agent-rgb),0.4)', color: 'var(--mm-color-agent-default)', fontWeight: 700, display: 'flex', alignItems: 'center', gap: 4 }}>
                        <Wand2 size={10} /> {typeConfig.icon} {typeConfig.label}
                      </span>
                    )}
                  </div>
                  {adaptiveUI && (
                    <span style={{ fontSize: '0.68rem', color: 'var(--txt-mut)', fontStyle: 'italic' }}>{typeConfig.hint}</span>
                  )}
                  {!adaptiveUI && (
                    <code style={{ fontSize: '0.68rem', color: 'var(--txt-mut)', fontFamily: 'JetBrains Mono,monospace' }}>
                      {submissionMode === 'code' ? 'Python' : 'Topic response'}
                    </code>
                  )}
                </div>

                {/* Adaptive: Checklist mode */}
                {adaptiveUI && detectedLessonType === 'checklist' ? (
                  <div style={{ display: 'grid', gap: 8 }}>
                    {(checklistItems.length ? checklistItems : ['Step 1', 'Step 2', 'Step 3']).map((item, i) => (
                      <label key={i} style={{ display: 'flex', alignItems: 'flex-start', gap: 10, cursor: 'pointer', padding: '8px 10px', borderRadius: 8, border: `1px solid ${checklistState[i] ? 'rgba(34,197,94,0.4)' : 'var(--border)'}`, background: checklistState[i] ? 'rgba(34,197,94,0.07)' : 'rgba(255,255,255,0.03)', transition: 'all 0.15s' }}>
                        <input type="checkbox" checked={!!checklistState[i]} onChange={() => setChecklistState(s => ({ ...s, [i]: !s[i] }))} style={{ marginTop: 2, accentColor: '#22c55e', flexShrink: 0 }} />
                        <span style={{ fontSize: '0.82rem', color: checklistState[i] ? 'var(--txt-mut)' : 'var(--txt-pri)', textDecoration: checklistState[i] ? 'line-through' : 'none', lineHeight: 1.5 }}>{item}</span>
                      </label>
                    ))}
                    <div style={{ marginTop: 8, fontSize: '0.72rem', color: 'var(--txt-mut)' }}>
                      {Object.values(checklistState).filter(Boolean).length} / {(checklistItems.length || 3)} steps completed
                    </div>
                  </div>

                /* Adaptive: Scenario / Writing / Knowledge — styled textarea */
                ) : (adaptiveUI && (detectedLessonType === 'scenario' || detectedLessonType === 'writing' || detectedLessonType === 'knowledge')) || submissionMode !== 'code' ? (
                  <textarea value={code} onChange={e => setCode(e.target.value)}
                    placeholder={typeConfig.hint}
                    style={{ width: '100%', height: 200, background: 'rgba(255,255,255,0.03)', border: `1px solid color-mix(in srgb, ${typeConfig.color} 27%, transparent)`, borderRadius: 8, padding: 14, fontSize: '0.86rem', fontFamily: 'inherit', color: 'var(--txt-pri)', resize: 'vertical', boxSizing: 'border-box', lineHeight: 1.85 }} />

                /* Code mode (default or adaptive code) */
                ) : (
                  <textarea value={code} onChange={e => setCode(e.target.value)}
                    placeholder="Write your solution here…"
                    style={{ width: '100%', height: 200, background: 'var(--shell)', border: '1px solid var(--border)', borderRadius: 8, padding: 12, fontSize: '0.82rem', fontFamily: 'JetBrains Mono,monospace', color: 'var(--txt-pri)', resize: 'vertical', boxSizing: 'border-box', lineHeight: 1.8 }} />
                )}
              </div>

              {/* Result feedback */}
              {result && (
                <div className="glass-card-solid" style={{ padding: 16, borderLeft: `3px solid ${result.mastery_evidence === false ? 'var(--border)' : result.passed ? '#22c55e' : '#ef4444'}`, flexShrink: 0 }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 }}>
                    {result.passed && result.mastery_evidence !== false ? <CheckCircle2 size={16} color="#22c55e" /> : null}
                    <p style={{ fontSize: '0.82rem', fontWeight: 700, color: result.mastery_evidence === false ? 'var(--txt-sec)' : result.passed ? '#22c55e' : result.error ? '#f87171' : '#ef4444', margin: 0 }}>
                      {result.mastery_evidence === false ? 'Coverage feedback (not mastery)' : result.passed ? '✓ Passed' : result.error ? 'Error' : '✗ Failed'}
                    </p>
                  </div>
                  <LessonStudyActions source="feedback" exerciseKey={sharedState?.workspace_recovery?.exercise_key} fallbackText={result.hint || result.assessment_note || ''} onRefresh={loadSharedState} onOpenTutor={onOpenTutor}>
                  {result.hint && <p style={{ fontSize: '0.82rem', color: 'var(--txt-sec)', lineHeight: 1.65, margin: 0 }}>{result.hint}</p>}
                  {result.assessment_note && <p style={{ fontSize: '0.74rem', color: 'var(--txt-sec)' }}>{result.assessment_note}</p>}
                  {result.criteria?.length > 0 && <ul>{result.criteria.map(criterion => <li key={criterion.id}>{criterion.id}: {criterion.feedback}</li>)}</ul>}
                  </LessonStudyActions>
                  {result.error && <pre style={{ fontSize: '0.76rem', fontFamily: 'JetBrains Mono,monospace', color: '#f87171', whiteSpace: 'pre-wrap', margin: 0 }}>{result.error}</pre>}
                  {result.recommendation && (
                    <p style={{ fontSize: '0.72rem', color: 'var(--txt-mut)', marginTop: 8, margin: '8px 0 0' }}>
                      Recommendation: {result.recommendation}
                    </p>
                  )}
                </div>
              )}

              <details className="atlas-learning-progress">
                <summary>Learning progress &amp; lesson flow</summary>
                <TutorJourneyRail currentStage={currentJourneyStage} progress={journeyProgress} onStageChange={setJourneyStageOverride} />
                <OutcomesCard
                  masteryTrend={Math.max(0, Math.min(1, outcomeSummary.mastery > 1 ? outcomeSummary.mastery / 100 : outcomeSummary.mastery))}
                  lessonsCompleted={lessonHistory.length}
                  totalLessons={Math.max(totalLessons, lessonHistory.length + 1)}
                  nextMilestone={outcomeSummary.focusAreas.length ? `Focus next: ${outcomeSummary.focusAreas.slice(0, 2).join(' · ')}` : `Continue with ${outcomeSummary.recommendedDifficulty} pacing.`}
                />
              </details>
            </>
          ) : (
            <div className="glass-card-solid" style={{ flex: 1, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', textAlign: 'center', gap: 16 }}>
              <div style={{ padding: 20, borderRadius: '50%', background: 'rgba(77,166,255,0.08)', border: '1px solid rgba(77,166,255,0.2)' }}>
                <GraduationCap size={36} color="var(--photon)" />
              </div>
              <div>
                <p style={{ color: 'var(--txt-pri)', fontSize: '1rem', fontWeight: 600, marginBottom: 8 }}>No active lesson</p>
                <p style={{ color: 'var(--txt-mut)', fontSize: '0.84rem', maxWidth: 380, lineHeight: 1.6 }}>
                  Enter a custom topic or pick a featured module track from the sidebar to begin.
                </p>
              </div>
              {lastSelectedModuleId && (
                <p style={{ color: 'var(--txt-mut)', fontSize: '0.72rem', margin: 0 }}>
                  Last used module: {formatSourceLabel(lastSelectedModuleId)}
                </p>
              )}
              <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', justifyContent: 'center' }}>
                {featuredTracks.map(t => (
                  <button key={t.id} onClick={() => { setTopic(t.topic); startLesson(t.topic, t) }} disabled={loading}
                    style={{ padding: '9px 14px', borderRadius: 8, border: '1px solid var(--border)', background: 'rgba(255,255,255,0.04)', color: 'var(--txt-sec)', fontSize: '0.8rem', cursor: 'pointer', fontWeight: 600, transition: 'all 0.15s', display: 'flex', alignItems: 'center', gap: 6 }}>
                    <span>{t.icon}</span> {t.label}
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
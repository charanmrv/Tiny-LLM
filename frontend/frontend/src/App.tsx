
import { useEffect, useMemo, useRef, useState, type FormEvent, type ChangeEvent } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import {
  LayoutDashboard, MessageSquare, Library, ClipboardList, Layers,
  CalendarDays, ChartNoAxesCombined, Settings, Search, Bell, Moon, Sun,
  Menu, X, Plus, Upload, Send, FileText, BookOpen, Sparkles,
  RefreshCw, GraduationCap, FolderOpen, CheckCircle2, AlertCircle,
  Trash2, RotateCcw, Brain, Target, Clock, Download, Eye
} from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import { Capacitor, registerPlugin } from '@capacitor/core'

type LlamaNativePlugin = {
  getVersion(): Promise<{ version: string }>
  getModelPath(): Promise<{ path: string }>
  loadModel(options: { path: string }): Promise<{ loaded: boolean; path: string }>
  generate(options: { prompt: string; maxTokens?: number }): Promise<{ text: string }>
}

const LlamaNative = registerPlugin<LlamaNativePlugin>('LlamaNative')

const API = import.meta.env.DEV ? '' : (Capacitor.getPlatform() === 'android' ? 'http://10.0.2.2:8000' : 'http://127.0.0.1:8000')

type Page =
  | 'Overview' | 'AI Assistant' | 'My Library' | 'Exam Centre'
  | 'Revision' | 'Study Planner' | 'My Progress' | 'Settings'

type FileItem = {
  year: string
  semester: string
  subject: string
  source: string
  relative_path: string
}

type Diagram = {
  id: string
  page: number | null
  source: string
  url: string
}

type ChatTurn = {
  id: string
  question: string
  answer: string
  sources: string[]
  diagrams: Diagram[]
  createdAt: string
}

type Task = {
  id: string
  title: string
  completed: boolean
}

type Flashcard = {
  id: string
  question: string
  answer: string
  createdAt: string
}

type Activity = {
  questions: number
  papers: number
  revision: number
  studyDays: string[]
}

const SUPPORTED_EXTENSIONS = [
  'pdf', 'docx', 'txt', 'png', 'jpg', 'jpeg', 'webp', 'tif', 'tiff'
]

const readStorage = <T,>(key: string, fallback: T): T => {
  try {
    const value = localStorage.getItem(key)
    return value ? JSON.parse(value) as T : fallback
  } catch {
    return fallback
  }
}

const saveStorage = (key: string, value: unknown) => {
  try {
    localStorage.setItem(key, JSON.stringify(value))
  } catch {
    // Local storage may be unavailable or full.
  }
}

async function readResponse(response: Response) {
  const text = await response.text()
  try {
    return text ? JSON.parse(text) : {}
  } catch {
    throw new Error('The server returned an invalid response.')
  }
}

function errorMessage(error: unknown, fallback: string) {
  return error instanceof Error ? error.message : fallback
}

// Shared Markdown renderer for AI answers, papers and revision content.
function MarkdownContent({ content }: { content: string }) {
  return (
    <div className="markdown-content">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          table: ({ children }) => (
            <div className="markdown-table-wrap">
              <table>{children}</table>
            </div>
          ),
          code: ({ className, children, ...props }) => {
            const isBlock = Boolean(className)
            return isBlock
              ? <code className={className} {...props}>{children}</code>
              : <code className="inline-code" {...props}>{children}</code>
          },
          a: ({ children, ...props }) => (
            <a {...props} target="_blank" rel="noreferrer">{children}</a>
          )
        }}
      >
        {content}
      </ReactMarkdown>
    </div>
  )
}

const nav: { group: string; items: { name: Page; icon: LucideIcon }[] }[] = [
  {
    group: 'STUDY SPACE',
    items: [
      { name: 'Overview', icon: LayoutDashboard },
      { name: 'AI Assistant', icon: MessageSquare },
      { name: 'My Library', icon: Library }
    ]
  },
  {
    group: 'LEARN & PRACTISE',
    items: [
      { name: 'Exam Centre', icon: ClipboardList },
      { name: 'Revision', icon: Layers },
      { name: 'Study Planner', icon: CalendarDays }
    ]
  },
  {
    group: 'YOUR PROGRESS',
    items: [{ name: 'My Progress', icon: ChartNoAxesCombined }]
  },
  {
    group: 'PREFERENCES',
    items: [{ name: 'Settings', icon: Settings }]
  }
]

function App() {
  const [page, setPage] = useState<Page>('Overview')
  const [dark, setDark] = useState(false)
  const [mobile, setMobile] = useState(false)

  const [health, setHealth] = useState('Checking')
  const [stats, setStats] = useState({
    chunks: 0,
    files: 0,
    subjects: [] as string[]
  })

  const [files, setFiles] = useState<FileItem[]>([])
  const [question, setQuestion] = useState('')
  const [chatTurns, setChatTurns] = useState<ChatTurn[]>(() =>
    readStorage<ChatTurn[]>('tinyllm-chat-history', [])
  )
  const [subject, setSubject] = useState(() => readStorage<string>('tinyllm-chat-subject', 'All'))
  const [selectedDocument, setSelectedDocument] = useState(() => readStorage<string>('tinyllm-chat-document', 'All'))
  const [viewingFile, setViewingFile] = useState<FileItem | null>(null)
  const [deletingFile, setDeletingFile] = useState<string | null>(null)
  const [marks, setMarks] = useState(5)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [nativeStatus, setNativeStatus] = useState('Not loaded')
  const [nativeBusy, setNativeBusy] = useState(false)
  const [nativeModelLoaded, setNativeModelLoaded] = useState(false)
  const [nativeOutput, setNativeOutput] = useState('')

  const abortController = useRef<AbortController | null>(null)
  const chatBodyRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    const body = chatBodyRef.current
    if (body) body.scrollTop = body.scrollHeight
  }, [chatTurns, busy])

  const [year, setYear] = useState('Year_3')
  const [semester, setSemester] = useState('Sem_5')
  const [uploadSubject, setUploadSubject] = useState('Computer_Science')

  const [paperModule, setPaperModule] = useState('Module 1')
  const [paperSubject, setPaperSubject] = useState('Computer_Science')
  const [questionCount, setQuestionCount] = useState(5)
  const [paper, setPaper] = useState('')
  const [paperSources, setPaperSources] = useState<string[]>([])

  const [plan, setPlan] = useState<Task[]>(() => {
    const stored = readStorage<any[]>('tinyllm-plan', [])
    return stored.map((item, index) =>
      typeof item === 'string'
        ? { id: `old-${index}`, title: item, completed: false }
        : item
    )
  })
  const [task, setTask] = useState('')

  const [flashcards, setFlashcards] = useState<Flashcard[]>(() =>
    readStorage<Flashcard[]>('tinyllm-flashcards', [])
  )
  const [flashQuestion, setFlashQuestion] = useState('')
  const [flashAnswer, setFlashAnswer] = useState('')
  const [flashTopic, setFlashTopic] = useState('')
  const [cardIndex, setCardIndex] = useState(0)
  const [showAnswer, setShowAnswer] = useState(false)

  const [search, setSearch] = useState('')

  const [activity, setActivity] = useState<Activity>(() =>
    readStorage<Activity>('tinyllm-activity', {
      questions: 0,
      papers: 0,
      revision: 0,
      studyDays: []
    })
  )

  useEffect(() => {
    saveStorage('tinyllm-chat-history', chatTurns)
  }, [chatTurns])

  useEffect(() => {
    saveStorage('tinyllm-chat-subject', subject)
    saveStorage('tinyllm-chat-document', selectedDocument)
  }, [subject, selectedDocument])

  const today = new Date().toLocaleDateString('en-US', {
    weekday: 'long',
    month: 'long',
    day: 'numeric',
    year: 'numeric'
  })

  function updatePlan(next: Task[]) {
    setPlan(next)
    saveStorage('tinyllm-plan', next)
  }

  function updateFlashcards(next: Flashcard[]) {
    setFlashcards(next)
    saveStorage('tinyllm-flashcards', next)
  }

  function updateActivity(type: keyof Pick<Activity, 'questions' | 'papers' | 'revision'>) {
    setActivity(previous => {
      const todayKey = new Date().toLocaleDateString('en-CA')
      const next: Activity = {
        ...previous,
        [type]: (previous[type] || 0) + 1,
        studyDays: [...new Set([...(previous.studyDays || []), todayKey])]
      }
      saveStorage('tinyllm-activity', next)
      return next
    })
  }

  async function refresh() {
    try {
      const [healthResponse, libraryResponse] = await Promise.all([
        fetch(`${API}/api/health`),
        fetch(`${API}/api/library/documents`)
      ])

      if (!healthResponse.ok || !libraryResponse.ok) {
        throw new Error('Backend unavailable')
      }

      const healthData = await readResponse(healthResponse)
      const libraryData = await readResponse(libraryResponse)

      const documents: FileItem[] = (libraryData.documents || []).map((item: any) => ({
        year: item.year || '—',
        semester: item.semester || '—',
        subject: item.subject || 'Uncategorised',
        source: item.source || item.filename || item.name || 'Untitled document',
        relative_path: item.relative_path || ''
      }))

      const subjects = [...new Set(
        documents.map(file => file.subject).filter(Boolean)
      )] as string[]

      setHealth(healthData.status === 'success' ? 'Connected' : 'Attention')
      setFiles(documents)
      if (selectedDocument !== 'All' && !documents.some(file => file.relative_path === selectedDocument)) {
        setSelectedDocument('All')
      }
      setStats({
        chunks: Number(healthData.chunks ?? healthData.total_chunks ?? 0),
        files: documents.length,
        subjects
      })

      if (subjects.length && !subjects.includes(paperSubject)) {
        setPaperSubject(subjects[0])
      }
    } catch {
      setHealth('Offline')
    }
  }

  async function deleteDocument(file: FileItem) {
    if (!file.relative_path || deletingFile) return

    const confirmed = window.confirm(
      `Delete "${file.source}" permanently? This removes the original file and its indexed study material.`
    )
    if (!confirmed) return

    setDeletingFile(file.relative_path)

    try {
      const encodedPath = file.relative_path
        .replaceAll('\\', '/')
        .split('/')
        .map(encodeURIComponent)
        .join('/')

      const response = await fetch(
        `${API}/api/library/documents/${encodedPath}`,
        { method: 'DELETE' }
      )
      const data = await readResponse(response)

      if (!response.ok) {
        throw new Error(data.detail || 'Could not delete this document.')
      }

      if (viewingFile?.relative_path === file.relative_path) {
        setViewingFile(null)
      }
      if (selectedDocument === file.relative_path) {
        setSelectedDocument('All')
      }

      await refresh()
      setNotice(`${file.source} was deleted successfully.`)
    } catch (error) {
      setNotice(errorMessage(error, 'Document deletion failed.'))
    } finally {
      setDeletingFile(null)
    }
  }

  useEffect(() => {
    void refresh()
  }, [])

  const filtered = useMemo(
    () => files.filter(file =>
      `${file.source} ${file.subject} ${file.year} ${file.semester}`
        .toLowerCase()
        .includes(search.toLowerCase())
    ),
    [files, search]
  )

  const subjectOptions = ['All', ...stats.subjects]
  const assistantDocuments = files.filter(file =>
    file.relative_path && (subject === 'All' || file.subject === subject)
  )
  const completedTasks = plan.filter(item => item.completed).length
  const pendingTasks = plan.length - completedTasks
  const activeFlashcard = flashcards[cardIndex]

  async function loadAndroidModel(): Promise<boolean> {
    if (Capacitor.getPlatform() !== 'android') {
      setNotice('Native Llama is available in the Android app.')
      return false
    }

    setNativeBusy(true)
    setNativeOutput('')
    setNativeStatus('Loading model...')
    setNotice('Loading local Llama 3.2 model...')

    try {
      await LlamaNative.getVersion()
      setNativeStatus('Native engine ready')
      const model = await LlamaNative.getModelPath()
      const result = await LlamaNative.loadModel({ path: model.path })

      if (!result.loaded) throw new Error('Model loading was not confirmed.')

      setNativeModelLoaded(true)
      setNativeStatus('Llama 3.2 loaded')
      setNotice('Native model loaded successfully.')
      return true
    } catch (error) {
      setNativeModelLoaded(false)
      setNativeStatus('Model loading failed')
      setNotice(errorMessage(error, 'Could not load Android model.'))
      return false
    } finally {
      setNativeBusy(false)
    }
  }

  async function testAndroidInference() {
    if (Capacitor.getPlatform() !== 'android') return

    setNativeBusy(true)
    setNativeOutput('')

    try {
      if (!nativeModelLoaded) {
        const loaded = await loadAndroidModel()
        if (!loaded) return
      }

      setNotice('Running local inference...')
      const result = await LlamaNative.generate({
        prompt: 'Explain what an algorithm is in two simple sentences.',
        maxTokens: 96
      })

      setNativeOutput(result.text || 'The model returned an empty response.')
      setNativeStatus('Inference test completed')
      setNotice('Native inference test completed.')
    } catch (error) {
      setNativeStatus('Inference failed')
      setNotice(errorMessage(error, 'Native inference failed.'))
    } finally {
      setNativeBusy(false)
    }
  }

  async function ask(e?: FormEvent) {
    e?.preventDefault()

    const askedQuestion = question.trim()
    if (!askedQuestion || busy) return

    const turnId = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
    const updateTurn = (patch: Partial<ChatTurn>) => {
      setChatTurns(previous => previous.map(turn =>
        turn.id === turnId ? { ...turn, ...patch } : turn
      ))
    }

    setChatTurns(previous => [...previous, {
      id: turnId,
      question: askedQuestion,
      answer: '',
      sources: [],
      diagrams: [],
      createdAt: new Date().toISOString()
    }])
    setQuestion('')

    const controller = new AbortController()
    abortController.current = controller

    setBusy(true)
    setNotice('Starting Llama 3.2...')

    let completed = false
    let receivedAnswer = ''
    let pendingAnswer = ''
    let animationFrame: number | null = null

    const flushPendingAnswer = () => {
      if (animationFrame !== null) {
        window.cancelAnimationFrame(animationFrame)
        animationFrame = null
      }

      if (pendingAnswer) {
        pendingAnswer = ''
        updateTurn({ answer: receivedAnswer })
      }
    }

    try {
      if (Capacitor.getPlatform() === 'android') {
      setNotice('Preparing your study materials...')
      const response = await fetch(`${API}/api/chat/prepare`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          query: askedQuestion,
          subject: subject === 'All' ? null : subject,
          document: selectedDocument === 'All' ? null : selectedDocument,
          marks
        }),
        signal: controller.signal
      })

      const data = await readResponse(response)
      if (!response.ok) {
        throw new Error(data.detail || 'Could not retrieve study materials.')
      }

      updateTurn({ sources: data.sources || [], diagrams: data.diagrams || [] })

      if (!data.has_material) {
        const fallback = data.fallback_answer || 'No relevant material was found in your selected study sources.'
        updateTurn({ answer: fallback })
        completed = true
        updateActivity('questions')
        setNotice('No matching study material was found.')
        return
      }

      if (!nativeModelLoaded) {
        setNotice('Loading the local Llama model...')
        const loaded = await loadAndroidModel()
        if (!loaded) throw new Error('Load the Android Llama model in Settings before asking questions.')
      }

      const messages = Array.isArray(data.messages) ? data.messages : []
      const prompt = messages.map((message: any) =>
        `${String(message.role || 'user').toUpperCase()}:\n${String(message.content || '')}`
      ).join('\n\n')

      if (!prompt.trim()) throw new Error('The backend returned an empty study prompt.')

      setNotice('Generating your answer with on-device Llama 3.2...')
      const tokenLimits: Record<number, number> = { 2: 120, 5: 256, 10: 256, 15: 256 }
      const result = await LlamaNative.generate({
        prompt,
        maxTokens: tokenLimits[marks] || 256
      })

      receivedAnswer = result.text || 'The local model returned an empty response.'
      updateTurn({ answer: receivedAnswer })
      completed = true
      setNativeStatus('Llama 3.2 ready')
      updateActivity('questions')
      setNotice('Answer generated using your retrieved study materials and on-device Llama.')
      return
    }
    const response = await fetch(`${API}/api/chat/stream`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          query: askedQuestion,
          subject: subject === 'All' ? null : subject,
          document: selectedDocument === 'All' ? null : selectedDocument,
          marks
        }),
        signal: controller.signal
      })

      if (!response.ok) {
        const data = await readResponse(response)
        throw new Error(data.detail || 'Could not generate an answer.')
      }

      if (!response.body) {
        throw new Error('Streaming is unavailable in this browser.')
      }

      const reader = response.body.getReader()
      const decoder = new TextDecoder()
      let buffer = ''

      const handleEvent = (line: string) => {
        if (!line.trim()) return

        let event: any

        try {
          event = JSON.parse(line)
        } catch {
          throw new Error('Invalid streaming data received from the backend.')
        }

        if (event.type === 'start') {
          updateTurn({ sources: event.sources || [], diagrams: event.diagrams || [] })
          setNotice('Generating your answer...')
        }

        if (event.type === 'token') {
          const token = event.content || ''
          receivedAnswer += token
          pendingAnswer += token

          if (animationFrame === null) {
            animationFrame = window.requestAnimationFrame(() => {
              const pending = pendingAnswer
              pendingAnswer = ''
              animationFrame = null
              if (pending) {
                updateTurn({ answer: receivedAnswer })
              }
            })
          }
        }

        if (event.type === 'done') {
          flushPendingAnswer()
          updateTurn({ sources: event.sources || [], diagrams: event.diagrams || [] })
          completed = true
        }

        if (event.type === 'error') {
          throw new Error(event.message || 'Generation failed.')
        }
      }

      while (true) {
        const { value, done } = await reader.read()
        if (done) break

        buffer += decoder.decode(value, { stream: true })

        const lines = buffer.split('\n')
        buffer = lines.pop() || ''

        for (const line of lines) {
          handleEvent(line)
        }
      }

      buffer += decoder.decode()

      if (buffer.trim()) {
        handleEvent(buffer)
      }

      if (completed) {
        updateActivity('questions')
        setNotice('Answer generated successfully.')
      } else if (!controller.signal.aborted) {
        setNotice('The response ended unexpectedly.')
      }

    } catch (error) {
      if (error instanceof Error && error.name === 'AbortError') {
        setNotice('Generation stopped. Partial answer preserved.')
      } else {
        const message = errorMessage(error, 'Unable to reach the AI engine.')
        setNotice(message)

        if (!receivedAnswer) {
          updateTurn({ answer: message })
        }
      }
    } finally {
      flushPendingAnswer()
      if (abortController.current === controller) {
        abortController.current = null
      }
      setBusy(false)
    }
  }

  function stopGeneration() {
    abortController.current?.abort()
    abortController.current = null
  }

  async function uploadFile(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0]
    if (!file) return

    const extension = file.name.split('.').pop()?.toLowerCase()
    if (!SUPPORTED_EXTENSIONS.includes(extension || '')) {
      setNotice('Unsupported file. Upload PDF, DOCX, TXT or an image.')
      e.target.value = ''
      return
    }

    const formData = new FormData()
    formData.append('file', file)
    formData.append('year', year)
    formData.append('semester', semester)
    formData.append('subject', uploadSubject)

    setBusy(true)
    setNotice('Uploading, extracting text and indexing your document...')

    try {
      const response = await fetch(`${API}/api/library/upload`, {
        method: 'POST',
        body: formData
      })

      const data = await readResponse(response)
      if (!response.ok) {
        throw new Error(data.detail || 'Upload failed.')
      }

      setNotice(`${data.filename || file.name} uploaded and indexed successfully. The AI Tutor is now set to use this document.`)
      if (data.subject) setSubject(data.subject)
      if (data.relative_path) setSelectedDocument(data.relative_path)
      await refresh()
    } catch (error) {
      setNotice(errorMessage(error, 'Upload failed.'))
    } finally {
      setBusy(false)
      e.target.value = ''
    }
  }

  async function generatePaper(e?: FormEvent) {
    e?.preventDefault()

    if (!paperSubject || !paperModule.trim()) {
      setNotice('Select a subject and enter a module.')
      return
    }

    setBusy(true)
    setPaper('')
    setPaperSources([])
    setNotice('')

    try {
      const response = await fetch(`${API}/api/question-paper`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          subject: paperSubject,
          module: paperModule,
          marks,
          question_count: questionCount
        })
      })

      const data = await readResponse(response)
      if (!response.ok) {
        throw new Error(data.detail || 'Question paper generation failed.')
      }

      setPaper(data.paper || 'No paper was generated.')
      setPaperSources(data.sources || [])
      updateActivity('papers')
    } catch (error) {
      setPaper(errorMessage(error, 'Could not connect to the AI engine.'))
    } finally {
      setBusy(false)
    }
  }

  function addTask(e: FormEvent) {
    e.preventDefault()
    if (!task.trim()) return

    updatePlan([
      ...plan,
      {
        id: crypto.randomUUID(),
        title: task.trim(),
        completed: false
      }
    ])
    setTask('')
  }

  function toggleTask(id: string) {
    updatePlan(plan.map(item =>
      item.id === id ? { ...item, completed: !item.completed } : item
    ))
  }

  function removeTask(id: string) {
    updatePlan(plan.filter(item => item.id !== id))
  }

  function addFlashcard(e?: FormEvent) {
    e?.preventDefault()
    if (!flashQuestion.trim() || !flashAnswer.trim()) return

    const card: Flashcard = {
      id: crypto.randomUUID(),
      question: flashQuestion.trim(),
      answer: flashAnswer.trim(),
      createdAt: new Date().toISOString()
    }

    updateFlashcards([card, ...flashcards])
    setFlashQuestion('')
    setFlashAnswer('')
    setCardIndex(0)
    setShowAnswer(false)
    setNotice('Flashcard saved successfully.')
  }

  async function generateFlashcard() {
    if (!flashTopic.trim() || busy) return

    setBusy(true)
    setNotice('Creating a revision card from your indexed notes...')

    try {
      const response = await fetch(`${API}/api/chat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          query: `Create ONE useful exam revision flashcard about "${flashTopic}". Use the indexed study material only. Format your response exactly as:
QUESTION: [one clear question]
ANSWER: [a concise but complete answer suitable for exam revision]`,
          subject: subject === 'All' ? null : subject,
          document: selectedDocument === 'All' ? null : selectedDocument,
          marks: 5
        })
      })

      const data = await readResponse(response)
      if (!response.ok) {
        throw new Error(data.detail || 'Flashcard generation failed.')
      }

      const result = String(data.answer || '')
      const questionMatch = result.match(/QUESTION\s*:\s*([\s\S]*?)(?=ANSWER\s*:|$)/i)
      const answerMatch = result.match(/ANSWER\s*:\s*([\s\S]*)/i)

      const newCard: Flashcard = {
        id: crypto.randomUUID(),
        question: questionMatch?.[1]?.trim() || `Explain ${flashTopic}`,
        answer: answerMatch?.[1]?.trim() || result.trim(),
        createdAt: new Date().toISOString()
      }

      updateFlashcards([newCard, ...flashcards])
      setFlashTopic('')
      setCardIndex(0)
      setShowAnswer(false)
      updateActivity('revision')
      setNotice('AI revision flashcard created and saved.')
    } catch (error) {
      setNotice(errorMessage(error, 'Could not create a flashcard.'))
    } finally {
      setBusy(false)
    }
  }

  function deleteFlashcard(id: string) {
    const next = flashcards.filter(card => card.id !== id)
    updateFlashcards(next)
    setCardIndex(Math.min(cardIndex, Math.max(0, next.length - 1)))
    setShowAnswer(false)
  }

  function exportFlashcards() {
    if (!flashcards.length) return

    const content = flashcards
      .map((card, index) =>
        `CARD ${index + 1}\nQUESTION: ${card.question}\nANSWER: ${card.answer}\n`
      )
      .join('\n-------------------------\n\n')

    const blob = new Blob([content], { type: 'text/plain;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = 'tiny-llm-revision-cards.txt'
    link.click()
    URL.revokeObjectURL(url)
  }

  function resetLocalData() {
    if (!window.confirm('Delete all local planner tasks, flashcards and activity? Your indexed documents will not be deleted.')) {
      return
    }

    updatePlan([])
    updateFlashcards([])
    setCardIndex(0)
    setShowAnswer(false)

    const emptyActivity: Activity = {
      questions: 0,
      papers: 0,
      revision: 0,
      studyDays: []
    }

    setActivity(emptyActivity)
    saveStorage('tinyllm-activity', emptyActivity)
    setNotice('Local study data cleared.')
  }

  function changeCard(index: number) {
    setCardIndex(Math.max(0, Math.min(flashcards.length - 1, index)))
    setShowAnswer(false)
  }

  return (
    <div className={dark ? 'app dark' : 'app light'}>
      <aside className={`sidebar ${mobile ? 'open' : ''}`}>
        <div className="brand">
          <div className="brand-mark"><GraduationCap size={21} /></div>
          <div>
            <b>TINY<span>LLM</span></b>
            <small>ACADEMIC WORKSPACE</small>
          </div>
          <button className="mobile-close" onClick={() => setMobile(false)}>
            <X />
          </button>
        </div>

        <div className="workspace-label">YOUR WORKSPACE</div>

        {nav.map(group => (
          <div className="nav-group" key={group.group}>
            <div className="nav-label">{group.group}</div>
            {group.items.map(item => (
              <button
                key={item.name}
                className={`nav-item ${page === item.name ? 'active' : ''}`}
                onClick={() => {
                  setPage(item.name)
                  setMobile(false)
                }}
              >
                <item.icon size={17} />
                <span>{item.name}</span>
                {item.name === 'My Library' && <em>{stats.files}</em>}
                {item.name === 'Revision' && <em>{flashcards.length}</em>}
              </button>
            ))}
          </div>
        ))}

        <div className="sidebar-bottom">
          <div className="status-line">
            <i className={health === 'Connected' ? 'online' : ''} />
            <span>AI ENGINE</span>
            <b>{health}</b>
          </div>
          <div className="profile">
            <div className="avatar">ST</div>
            <div>
              <b>Student workspace</b>
              <small>VTU • Engineering</small>
            </div>
            <Settings size={16} />
          </div>
        </div>
      </aside>

      {mobile && <div className="scrim" onClick={() => setMobile(false)} />}

      <main className="main">
        <header className="topbar">
          <button className="icon-btn mobile-menu" onClick={() => setMobile(true)}>
            <Menu />
          </button>

          <div className="crumb">
            Workspace <span>/</span> <b>{page}</b>
          </div>

          <div className="top-actions">
            <div className="searchbox">
              <Search size={16} />
              <input
                placeholder="Search your library..."
                value={search}
                onChange={e => {
                  setSearch(e.target.value)
                  if (page !== 'My Library') setPage('My Library')
                }}
              />
              <kbd>Ctrl K</kbd>
            </div>
            <button className="icon-btn" title="Notifications" onClick={() => setNotice('You are all caught up!')}>
              <Bell size={18} />
            </button>
            <button className="icon-btn" onClick={() => setDark(!dark)} title="Toggle theme">
              {dark ? <Sun size={18} /> : <Moon size={18} />}
            </button>
            <div className="avatar small">ST</div>
          </div>
        </header>

        <div className="content">

          {page === 'Overview' && (
            <>
              <div className="page-heading">
                <div>
                  <div className="eyebrow">{today.toUpperCase()}</div>
                  <h1>Your academic <i>command centre.</i></h1>
                  <p>Everything you need to study smarter, organised in one place.</p>
                </div>
                <button className="primary" onClick={() => setPage('AI Assistant')}>
                  <Sparkles size={16} /> Ask your AI tutor
                </button>
              </div>

              <section className="hero">
                <div className="hero-copy">
                  <div className="hero-tag"><Sparkles size={14} /> YOUR VTU STUDY COMPANION</div>
                  <h2>Make every study<br />session <i>count.</i></h2>
                  <p>Ask questions from your own notes, prepare exam-ready answers, and keep your learning organised.</p>
                  <button className="hero-btn" onClick={() => setPage('AI Assistant')}>
                    Start learning <span>→</span>
                  </button>
                </div>
                <div className="hero-art">
                  <div className="orbit orbit1" />
                  <div className="orbit orbit2" />
                  <div className="book-graphic">
                    <BookOpen size={66} />
                    <Sparkles className="spark" size={24} />
                  </div>
                  <div className="floating-card"><span>✦</span> Grounded in your notes</div>
                </div>
              </section>

              <div className="section-head">
                <div>
                  <h3>Workspace overview</h3>
                  <p>Your library and knowledge base at a glance.</p>
                </div>
                <button className="text-btn" onClick={() => void refresh()}>
                  <RefreshCw size={14} /> Refresh data
                </button>
              </div>

              <div className="stats-grid">
                <Stat icon={FileText} label="Indexed documents" value={stats.files} />
                <Stat icon={Layers} label="Knowledge chunks" value={stats.chunks} />
                <Stat icon={BookOpen} label="Subjects covered" value={stats.subjects.length} />
                <Stat icon={CheckCircle2} label="AI engine" value={health} />
              </div>

              <div className="two-col">
                <div className="panel">
                  <div className="panel-head">
                    <div><h3>Jump back in</h3><p>Pick up where you want to focus.</p></div>
                  </div>
                  <div className="quick-grid">
                    <Quick icon={MessageSquare} title="AI Assistant" desc="Ask from your study material" onClick={() => setPage('AI Assistant')} />
                    <Quick icon={Library} title="Smart Library" desc="Manage your learning resources" onClick={() => setPage('My Library')} />
                    <Quick icon={ClipboardList} title="Exam Centre" desc="Prepare mark-wise answers" onClick={() => setPage('Exam Centre')} />
                    <Quick icon={CalendarDays} title="Study Planner" desc="Organise your next session" onClick={() => setPage('Study Planner')} />
                    <Quick icon={Brain} title="Revision" desc="Practise saved flashcards" onClick={() => setPage('Revision')} />
                    <Quick icon={ChartNoAxesCombined} title="My Progress" desc="Track your study activity" onClick={() => setPage('My Progress')} />
                  </div>
                </div>

                <div className="panel">
                  <div className="panel-head">
                    <div><h3>Subject collection</h3><p>Subjects found in your indexed notes.</p></div>
                  </div>
                  {stats.subjects.length
                    ? stats.subjects.slice(0, 6).map((item, index) => (
                      <div className="subject-row" key={item}>
                        <div className="subject-icon">{['CS', 'AI', 'DB', 'EC', 'MA', 'OS'][index % 6]}</div>
                        <b>{item.replaceAll('_', ' ')}</b>
                        <span>Indexed</span>
                      </div>
                    ))
                    : <Empty text="No subjects indexed yet. Upload your notes to begin." />}
                </div>
              </div>
            </>
          )}

          {page === 'AI Assistant' && (
            <>
              <Heading
                eyebrow="YOUR PERSONAL ACADEMIC TUTOR"
                title="Ask. Understand. <i>Excel.</i>"
                desc="Answers are retrieved from your indexed study materials and generated by your local Ollama model."
              />

              <div className="chat-layout">
                <div className="panel chat-panel">
                  <div className="chat-top">
                    <div className="engine-dot" />
                    <b>Tiny LLM Tutor</b>
                    <span>• Grounded answers • Llama 3.2</span>
                  </div>

                  <div className="chat-body" ref={chatBodyRef}>
                    {chatTurns.length === 0 ? (
                      <div className="chat-welcome">
                        <div className="welcome-icon"><Sparkles /></div>
                        <h2>What are we learning today?</h2>
                        <p>Ask a question from your uploaded VTU notes. Choose the subject and document to keep answers grounded in the right material.</p>
                        <div className="suggestions">
                          {[
                            'Define finite automata.',
                            'Explain the working of a compiler.',
                            'What is the difference between AI and ML?'
                          ].map(item => (
                            <button key={item} onClick={() => setQuestion(item)}>{item} →</button>
                          ))}
                        </div>
                      </div>
                    ) : chatTurns.map((turn, index) => (
                      <article className="chat-turn" key={turn.id}>
                        <div className="user-bubble">{turn.question}</div>
                        <div className="answer-block">
                          <div className="answer-label"><Sparkles size={15} /> TINY LLM RESPONSE <span>#{index + 1}</span></div>
                          {turn.answer ? (
                            <div className="answer-text"><MarkdownContent content={turn.answer} />
                              {busy && index === chatTurns.length - 1 && <span className="stream-cursor"> ▍</span>}
                            </div>
                          ) : (
                            <p className="muted">{busy && index === chatTurns.length - 1 ? 'Retrieving relevant notes and generating your answer...' : 'No response was saved for this question.'}</p>
                          )}
                          {turn.diagrams.length > 0 && (
                            <div className="diagram-section">
                              <h3>Related diagrams from your notes</h3>
                              <div className="diagram-grid">
                                {turn.diagrams.map(diagram => (
                                  <div className="diagram-card" key={diagram.id}>
                                    <img src={`${API}${diagram.url}`} alt={`Study material diagram from ${diagram.source || 'uploaded notes'}`} loading="lazy" />
                                    <div className="diagram-caption"><b>{diagram.source || 'Study material'}</b>{diagram.page && <span>Page {diagram.page}</span>}</div>
                                  </div>
                                ))}
                              </div>
                            </div>
                          )}
                          {turn.sources.length > 0 && (
                            <div className="source-list">
                              <b>Sources referenced</b>
                              {turn.sources.map((source, sourceIndex) => (
                                <span key={`${source}-${sourceIndex}`}><FileText size={13} />{source}</span>
                              ))}
                            </div>
                          )}
                        </div>
                      </article>
                    ))}
                  </div>

                  <form className="composer" onSubmit={ask}>
                    <textarea
                      value={question}
                      onChange={e => setQuestion(e.target.value)}
                      onKeyDown={e => {
                        if (e.key === 'Enter' && !e.shiftKey) {
                          e.preventDefault()
                          if (!busy && question.trim()) void ask()
                        }
                      }}
                      placeholder="Ask a question... (Enter to send, Shift+Enter for a new line)"
                      rows={2}
                      disabled={busy}
                    />
                    <div className="composer-bottom">
                      <span>
                        {busy
                          ? 'Llama 3.2 is generating your answer...'
                          : 'Answers are based on your indexed notes.'}
                      </span>

                      {busy ? (
                        <button
                          type="button"
                          className="send-btn"
                          onClick={stopGeneration}
                        >
                          <X size={16} /> Stop generation
                        </button>
                      ) : (
                        <button
                          type="submit"
                          className="send-btn"
                          disabled={!question.trim()}
                        >
                          <Send size={16} /> Generate answer
                        </button>
                      )}
                    </div>
                  </form>
                </div>

                <div className="panel settings-panel">
                  <h3>Answer settings</h3>
                  <label>SUBJECT FILTER</label>
                  <select value={subject} onChange={e => {
                    setSubject(e.target.value)
                    setSelectedDocument('All')
                  }}>
                    {subjectOptions.map(item => <option key={item}>{item}</option>)}
                  </select>

                  <label>DOCUMENT FILTER</label>
                  <select
                    value={selectedDocument}
                    onChange={e => setSelectedDocument(e.target.value)}
                  >
                    <option value="All">All documents in selected subject</option>
                    {assistantDocuments.map(file => (
                      <option key={file.relative_path} value={file.relative_path}>
                        {file.source}
                      </option>
                    ))}
                  </select>
                  {selectedDocument !== 'All' && (
                    <p className="document-scope-hint">
                      Tutor source locked to: {assistantDocuments.find(file => file.relative_path === selectedDocument)?.source || 'selected document'}
                    </p>
                  )}

                  <label>ANSWER LENGTH</label>
                  <div className="mark-options">
                    {[2, 5, 10, 15].map(mark => (
                      <button type="button" key={mark} className={marks === mark ? 'selected' : ''} onClick={() => setMarks(mark)}>
                        {mark} marks
                      </button>
                    ))}
                  </div>

                  <div className="note-box">
                    <AlertCircle size={16} />
                    <p>Upload your notes in My Library for answers grounded in your study material.</p>
                  </div>

                  <button className="text-btn" onClick={() => {
                    stopGeneration()
                    setQuestion('')
                    setChatTurns([])
                    setNotice('')
                  }}>
                    <RotateCcw size={14} /> Clear conversation
                  </button>
                </div>
              </div>
            </>
          )}

          {page === 'My Library' && (
            <>
              <Heading
                eyebrow="KNOWLEDGE BASE"
                title="Your study <i>library.</i>"
                desc="Upload PDFs, Word documents, text notes, scanned pages and images. Files are processed for retrieval."
              />

              <div className="panel upload-panel">
                <div className="upload-icon"><Upload /></div>
                <div>
                  <h3>Add study material</h3>
                  <p>Supported: PDF, DOCX, TXT, PNG, JPG, WEBP and TIFF</p>
                </div>

                <div className="upload-fields">
                  <select value={year} onChange={e => setYear(e.target.value)}>
                    <option>Year_1</option><option>Year_2</option><option>Year_3</option><option>Year_4</option>
                  </select>
                  <select value={semester} onChange={e => setSemester(e.target.value)}>
                    {[1, 2, 3, 4, 5, 6, 7, 8].map(number => <option key={number}>Sem_{number}</option>)}
                  </select>
                  <input value={uploadSubject} onChange={e => setUploadSubject(e.target.value)} placeholder="Subject folder name" />
                </div>

                <label className="upload-button">
                  <Plus size={16} /> Choose file
                  <input
                    type="file"
                    accept=".pdf,.docx,.txt,.png,.jpg,.jpeg,.webp,.tif,.tiff"
                    onChange={uploadFile}
                    disabled={busy}
                  />
                </label>
                {notice && <p className="notice">{notice}</p>}
              </div>

              <div className="section-head">
                <div><h3>Indexed materials</h3><p>{filtered.length} matching documents in your knowledge base.</p></div>
                <button className="text-btn" onClick={() => void refresh()}><RefreshCw size={14} /> Refresh</button>
              </div>

              <div className="panel table-panel">
                {filtered.length ? (
                  <table>
                    <thead>
                      <tr><th>DOCUMENT</th><th>YEAR</th><th>SEMESTER</th><th>SUBJECT</th><th>STATUS</th><th>ACTION</th></tr>
                    </thead>
                    <tbody>
                      {filtered.map((file, index) => (
                        <tr key={`${file.source}-${file.subject}-${index}`}>
                          <td><FileText size={16} /><b>{file.source}</b></td>
                          <td>{file.year}</td>
                          <td>{file.semester}</td>
                          <td>{file.subject.replaceAll('_', ' ')}</td>
                          <td><span className="indexed"><i /> Indexed</span></td>
                          <td>
                            <div className="document-actions">
                              <button
                                type="button"
                                className="view-document-btn"
                                onClick={() => setViewingFile(file)}
                                disabled={!file.relative_path || !!deletingFile}
                              >
                                <Eye size={14} /> View
                              </button>
                              <button
                                type="button"
                                className="delete-document-btn"
                                onClick={() => void deleteDocument(file)}
                                disabled={!file.relative_path || !!deletingFile}
                                title="Delete document"
                              >
                                <Trash2 size={14} />
                                {deletingFile === file.relative_path ? 'Deleting...' : 'Delete'}
                              </button>
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                ) : <Empty text="No matching documents. Upload your first study document above." />}
              </div>
            </>
          )}

          {page === 'Exam Centre' && (
            <>
              <Heading
                eyebrow="AI EXAM PREPARATION"
                title="Generate your <i>question paper.</i>"
                desc="Create VTU-style questions and answers using your uploaded study materials."
              />

              <div className="panel settings-panel">
                <h3>Question paper settings</h3>
                <form onSubmit={generatePaper}>
                  <label>SUBJECT</label>
                  <select value={paperSubject} onChange={e => setPaperSubject(e.target.value)}>
                    {(stats.subjects.length ? stats.subjects : ['Computer_Science']).map(item => (
                      <option key={item} value={item}>{item.replaceAll('_', ' ')}</option>
                    ))}
                  </select>

                  <label>MODULE</label>
                  <input value={paperModule} onChange={e => setPaperModule(e.target.value)} placeholder="Example: Module 1" />

                  <label>MARKS PER QUESTION</label>
                  <div className="mark-options">
                    {[2, 5, 10, 15].map(mark => (
                      <button type="button" key={mark} className={marks === mark ? 'selected' : ''} onClick={() => setMarks(mark)}>
                        {mark} marks
                      </button>
                    ))}
                  </div>

                  <label>NUMBER OF QUESTIONS</label>
                  <input
                    type="number"
                    min="1"
                    max="20"
                    value={questionCount}
                    onChange={e => setQuestionCount(Math.max(1, Math.min(20, Number(e.target.value))))}
                  />

                  <button className="primary" type="submit" disabled={busy}>
                    <Sparkles size={16} /> {busy ? 'Generating paper...' : 'Generate question paper'}
                  </button>
                </form>
              </div>

              {notice && <p className="notice">{notice}</p>}

              {paper && (
                <div id="paper-print-area" className="panel" style={{ marginTop: 24, padding: 24 }}>
                  <div className="panel-head">
                    <div><h3>Generated question paper</h3><p>Generated from your indexed study materials.</p></div>
                    <button className="text-btn no-print" onClick={() => window.print()}>
                      <FileText size={15} /> Print / Save PDF
                    </button>
                  </div>

                  <div className="answer-text">
                    <MarkdownContent content={paper} />
                  </div>

                  {paperSources.length > 0 && (
                    <div className="source-list">
                      <b>Study materials referenced</b>
                      {paperSources.map((source, index) => (
                        <span key={`${source}-${index}`}><FileText size={13} />{source}</span>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </>
          )}

          {page === 'Revision' && (
            <>
              <Heading
                eyebrow="RECALL & RETENTION"
                title="Make knowledge <i>stick.</i>"
                desc="Create flashcards manually or generate them with AI from your indexed study materials."
              />

              <div className="panel settings-panel">
                <h3><Sparkles size={17} /> Generate with AI</h3>
                <p>Enter a topic and Tiny LLM will create a question and answer from your notes.</p>
                <label>REVISION TOPIC</label>
                <input value={flashTopic} onChange={e => setFlashTopic(e.target.value)} placeholder="Example: Finite Automata, DBMS, RMI..." />
                <button className="primary" onClick={() => void generateFlashcard()} disabled={busy || !flashTopic.trim()}>
                  <Brain size={16} /> {busy ? 'Generating...' : 'Generate flashcard from notes'}
                </button>
              </div>

              <div className="panel settings-panel" style={{ marginTop: 20 }}>
                <h3><Plus size={17} /> Create your own flashcard</h3>
                <form onSubmit={addFlashcard}>
                  <label>QUESTION</label>
                  <textarea rows={2} value={flashQuestion} onChange={e => setFlashQuestion(e.target.value)} placeholder="Enter a question..." />
                  <label>ANSWER</label>
                  <textarea rows={3} value={flashAnswer} onChange={e => setFlashAnswer(e.target.value)} placeholder="Enter the answer..." />
                  <button className="primary" type="submit"><Plus size={16} /> Save flashcard</button>
                </form>
              </div>

              {notice && <p className="notice">{notice}</p>}

              <div className="section-head">
                <div><h3>Your revision cards</h3><p>{flashcards.length} saved flashcards. Flip a card to reveal its answer.</p></div>
                <button className="text-btn" onClick={exportFlashcards} disabled={!flashcards.length}>
                  <Download size={14} /> Export cards
                </button>
              </div>

              {flashcards.length > 0 ? (
                <>
                  <div className="panel revision-card">
                    <div className="welcome-icon"><Brain /></div>
                    <h2>{showAnswer ? 'Flashcard answer' : 'Flashcard question'}</h2>
                    <div className="answer-text" style={{ margin: '20px 0' }}>
                      <MarkdownContent content={showAnswer ? activeFlashcard?.answer || '' : activeFlashcard?.question || ''} />
                    </div>
                    <div className="mark-options" style={{ justifyContent: 'center', marginTop: 16 }}>
                      <button type="button" disabled={cardIndex === 0} onClick={() => changeCard(cardIndex - 1)}>Previous</button>
                      <button type="button" className="selected" onClick={() => setShowAnswer(value => !value)}>
                        <Eye size={14} /> {showAnswer ? 'Show question' : 'Flip card'}
                      </button>
                      <button type="button" disabled={cardIndex >= flashcards.length - 1} onClick={() => changeCard(cardIndex + 1)}>Next</button>
                    </div>
                    <p>{cardIndex + 1} of {flashcards.length} cards</p>
                  </div>

                  <div className="two-col">
                    {flashcards.map((card, index) => (
                      <div className="panel" key={card.id}>
                        <div className="panel-head">
                          <div><h3>Card {index + 1}</h3><p>{new Date(card.createdAt).toLocaleDateString()}</p></div>
                          <button className="icon-btn" title="Delete card" onClick={() => deleteFlashcard(card.id)}><Trash2 size={16} /></button>
                        </div>
                        <b>{card.question}</b>
                        <button className="text-btn" style={{ marginTop: 14 }} onClick={() => {
                          setCardIndex(index)
                          setShowAnswer(false)
                        }}><Eye size={14} /> Practise this card</button>
                      </div>
                    ))}
                  </div>
                </>
              ) : (
                <div className="panel revision-card">
                  <div className="welcome-icon"><Layers /></div>
                  <h2>Your revision deck is empty.</h2>
                  <p>Create a flashcard above or ask AI to generate one from your uploaded notes.</p>
                </div>
              )}
            </>
          )}

          {page === 'Study Planner' && (
            <>
              <Heading
                eyebrow="PERSONAL STUDY ROUTINE"
                title="Plan your next <i>session.</i>"
                desc="Add study goals, mark them complete and track your daily progress."
              />

              <div className="stats-grid">
                <Stat icon={Target} label="Total goals" value={plan.length} />
                <Stat icon={CheckCircle2} label="Completed" value={completedTasks} />
                <Stat icon={Clock} label="Remaining" value={pendingTasks} />
                <Stat icon={ChartNoAxesCombined} label="Completion" value={`${plan.length ? Math.round(completedTasks / plan.length * 100) : 0}%`} />
              </div>

              <div className="panel planner">
                <form onSubmit={addTask}>
                  <input value={task} onChange={e => setTask(e.target.value)} placeholder="Add a study goal (e.g. Revise DFA and NFA)..." />
                  <button className="primary" type="submit"><Plus size={16} /> Add goal</button>
                </form>

                {plan.length ? plan.map(item => (
                  <div className="task-row" key={item.id}>
                    <input
                      type="checkbox"
                      checked={item.completed}
                      onChange={() => toggleTask(item.id)}
                      aria-label={`Complete ${item.title}`}
                    />
                    <b style={{ textDecoration: item.completed ? 'line-through' : 'none', opacity: item.completed ? 0.6 : 1 }}>
                      {item.title}
                    </b>
                    <button onClick={() => removeTask(item.id)}><Trash2 size={14} /> Remove</button>
                  </div>
                )) : <Empty text="No study goals yet. Add one above to build your plan." />}
              </div>
            </>
          )}

          {page === 'My Progress' && (
            <>
              <Heading
                eyebrow="LEARNING INSIGHTS"
                title="Your progress, <i>in view.</i>"
                desc="Track your study activity, completed goals, revision cards and indexed material."
              />

              <div className="stats-grid">
                <Stat icon={FileText} label="Indexed documents" value={stats.files} />
                <Stat icon={Layers} label="Knowledge chunks" value={stats.chunks} />
                <Stat icon={BookOpen} label="Subjects covered" value={stats.subjects.length} />
                <Stat icon={MessageSquare} label="Questions asked" value={activity.questions || 0} />
                <Stat icon={ClipboardList} label="Papers generated" value={activity.papers || 0} />
                <Stat icon={Brain} label="Revision sessions" value={activity.revision || 0} />
                <Stat icon={CheckCircle2} label="Goals completed" value={completedTasks} />
                <Stat icon={CalendarDays} label="Study days" value={(activity.studyDays || []).length} />
              </div>

              <div className="two-col">
                <div className="panel">
                  <h3>Study goal completion</h3>
                  <p>{completedTasks} of {plan.length} goals completed</p>
                  <div style={{ height: 12, background: 'var(--border, #ddd)', borderRadius: 20, overflow: 'hidden', margin: '18px 0' }}>
                    <div style={{
                      height: '100%',
                      width: `${plan.length ? completedTasks / plan.length * 100 : 0}%`,
                      background: 'var(--accent, #8b7cf6)',
                      borderRadius: 20,
                      transition: 'width .3s'
                    }} />
                  </div>
                  <b>{plan.length ? Math.round(completedTasks / plan.length * 100) : 0}% completed</b>
                </div>

                <div className="panel">
                  <h3>Learning activity</h3>
                  <div className="subject-row"><MessageSquare size={17} /><b>AI questions</b><span>{activity.questions || 0}</span></div>
                  <div className="subject-row"><ClipboardList size={17} /><b>Exam papers</b><span>{activity.papers || 0}</span></div>
                  <div className="subject-row"><Brain size={17} /><b>Revision sessions</b><span>{activity.revision || 0}</span></div>
                  <div className="subject-row"><Layers size={17} /><b>Saved flashcards</b><span>{flashcards.length}</span></div>
                </div>
              </div>

              <div className="panel">
                <h3>Coverage by subject</h3>
                {stats.subjects.length
                  ? stats.subjects.map(item => (
                    <div className="subject-row" key={item}>
                      <div className="subject-icon">学</div>
                      <b>{item.replaceAll('_', ' ')}</b>
                      <span>In knowledge base</span>
                    </div>
                  ))
                  : <Empty text="Upload materials to see your subject coverage here." />}
              </div>
            </>
          )}

          {page === 'Settings' && (
            <>
              <Heading
                eyebrow="PREFERENCES"
                title="Workspace <i>settings.</i>"
                desc="Configure the local academic engine and display preferences."
              />

              <div className="panel settings-page">
                <h3>Android native Llama engine</h3>
                <p>Load the local GGUF model and test on-device inference.</p>

                <div className="setting-row">
                  <div><b>Native engine status</b><p>{nativeStatus}</p></div>
                  <span className={nativeModelLoaded ? 'pill-good' : 'pill-warn'}>
                    {nativeModelLoaded ? 'Ready' : 'Not ready'}
                  </span>
                </div>

                <div className="setting-row">
                  <div><b>Load local model</b><p>Uses llama3.2.gguf in Android app storage.</p></div>
                  <button className="text-btn" onClick={() => void loadAndroidModel()}
                    disabled={nativeBusy || Capacitor.getPlatform() !== 'android'}>
                    <Brain size={15} /> {nativeBusy ? 'Please wait...' : 'Load model'}
                  </button>
                </div>

                <div className="setting-row">
                  <div><b>Test local inference</b><p>Generate a response directly on this device.</p></div>
                  <button className="text-btn" onClick={() => void testAndroidInference()}
                    disabled={nativeBusy || Capacitor.getPlatform() !== 'android'}>
                    <Sparkles size={15} /> Test inference
                  </button>
                </div>

                {nativeOutput && <div className="answer-text" style={{ marginTop: 16 }}>
                  <b>Native model response</b><p>{nativeOutput}</p>
                </div>}

                <h3 style={{ marginTop: 28 }}>Connection</h3>

                <div className="setting-row">
                  <div><b>FastAPI backend</b><p>Local service at http://localhost:8000</p></div>
                  <span className={health === 'Connected' ? 'pill-good' : 'pill-warn'}>{health}</span>
                </div>

                <div className="setting-row">
                  <div><b>Ollama model</b><p>Default model: llama3.2</p></div>
                  <span className="pill">Local</span>
                </div>

                <div className="setting-row">
                  <div><b>Appearance</b><p>Switch between dark and light workspace themes.</p></div>
                  <button className="text-btn" onClick={() => setDark(!dark)}>
                    {dark ? <Sun size={15} /> : <Moon size={15} />} Toggle theme
                  </button>
                </div>

                <div className="setting-row">
                  <div><b>Refresh connection</b><p>Check backend, ChromaDB and indexed material count.</p></div>
                  <button className="text-btn" onClick={() => void refresh()}><RefreshCw size={15} /> Check now</button>
                </div>

                <div className="setting-row">
                  <div><b>Saved study data</b><p>Planner goals, flashcards and activity are stored in this browser.</p></div>
                  <span className="pill">Local storage</span>
                </div>

                <div className="setting-row">
                  <div><b>Export revision cards</b><p>Download your saved flashcards as a text file.</p></div>
                  <button className="text-btn" onClick={exportFlashcards} disabled={!flashcards.length}>
                    <Download size={15} /> Export
                  </button>
                </div>

                <div className="setting-row">
                  <div><b>Clear local study data</b><p>Delete planner tasks, flashcards and activity from this browser.</p></div>
                  <button className="text-btn" onClick={resetLocalData}>
                    <Trash2 size={15} /> Clear local data
                  </button>
                </div>
                {notice && <p className="notice">{notice}</p>}
              </div>
            </>
          )}

          {viewingFile && (
            <div
              className="document-viewer-backdrop"
              onClick={() => setViewingFile(null)}
            >
              <section
                className="document-viewer"
                role="dialog"
                aria-modal="true"
                aria-label={`Preview ${viewingFile.source}`}
                onClick={event => event.stopPropagation()}
              >
                <div className="document-viewer-header">
                  <div>
                    <b>{viewingFile.source}</b>
                    <small>
                      {viewingFile.subject.replaceAll('_', ' ')} · Original uploaded document
                    </small>
                  </div>
                  <button
                    type="button"
                    className="icon-btn"
                    aria-label="Close document preview"
                    onClick={() => setViewingFile(null)}
                  >
                    <X size={19} />
                  </button>
                </div>
                <iframe
                  title={`Preview of ${viewingFile.source}`}
                  src={`${API}/api/library/view/${viewingFile.relative_path.replaceAll('\\', '/').split('/').map(encodeURIComponent).join('/')}`}
                />
              </section>
            </div>
          )}

          <footer>
            TINY LLM <span>•</span> ACADEMIC WORKSPACE <span>•</span> LOCAL-FIRST LEARNING
          </footer>
        </div>
      </main>
    </div>
  )
}

function Stat({ icon: Icon, label, value }: {
  icon: LucideIcon
  label: string
  value: string | number
}) {
  return (
    <div className="stat">
      <div className="stat-icon"><Icon size={18} /></div>
      <div><small>{label}</small><strong>{value}</strong></div>
    </div>
  )
}

function Heading({ eyebrow, title, desc }: {
  eyebrow: string
  title: string
  desc: string
}) {
  return (
    <div className="page-heading">
      <div>
        <div className="eyebrow">{eyebrow}</div>
        <h1 dangerouslySetInnerHTML={{ __html: title }} />
        <p>{desc}</p>
      </div>
    </div>
  )
}

function Quick({ icon: Icon, title, desc, onClick }: {
  icon: LucideIcon
  title: string
  desc: string
  onClick: () => void
}) {
  return (
    <button className="quick-item" onClick={onClick}>
      <div><Icon size={18} /></div>
      <b>{title}</b>
      <small>{desc}</small>
      <span>→</span>
    </button>
  )
}

function Empty({ text }: { text: string }) {
  return (
    <div className="empty">
      <FolderOpen size={24} />
      <p>{text}</p>
    </div>
  )
}

export default App


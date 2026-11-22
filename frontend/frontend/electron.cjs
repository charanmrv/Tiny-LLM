const { app, BrowserWindow } = require('electron')
const { spawn } = require('child_process')
const path = require('path')
const fs = require('fs')
const http = require('http')

let mainWindow
let backendProcess

const projectRoot = path.resolve(__dirname, '../..')
const userData = app.getPath('userData')
const dataRoot = path.join(userData, 'tinyllm')

function prepareUserData() {
  const source = app.isPackaged
    ? path.join(process.resourcesPath, 'initial-data')
    : path.join(projectRoot, 'tinyllm')

  fs.mkdirSync(dataRoot, { recursive: true })

  const folders = app.isPackaged
    ? ['syllabus', 'vector_db', 'models']
    : ['syllabus', 'vector_db', 'models']

  for (const folder of folders) {
    const destination = path.join(dataRoot, folder)
    const original = path.join(source, folder)

    if (!fs.existsSync(destination) && fs.existsSync(original)) {
      fs.cpSync(original, destination, { recursive: true })
    }
  }

  fs.mkdirSync(path.join(dataRoot, 'assets', 'diagrams'), {
    recursive: true
  })
}

function startBackend() {
  const env = {
    ...process.env,
    TINYLLM_DATA_DIR: userData,
    OLLAMA_MODEL: 'llama3.2',
    HF_HUB_OFFLINE: '1',
    TRANSFORMERS_OFFLINE: '1'
  }

  if (app.isPackaged) {
    const executable = path.join(
      process.resourcesPath,
      'backend',
      'TinyLLMBackend.exe'
    )

    if (!fs.existsSync(executable)) {
      throw new Error('Packaged backend executable is missing: ' + executable)
    }

    backendProcess = spawn(executable, [], {
      cwd: userData,
      env,
      windowsHide: true
    })
  } else {
    const pythonPath = path.join(
      projectRoot,
      'backend',
      '.venv',
      'Scripts',
      'python.exe'
    )

    backendProcess = spawn(pythonPath, [
      '-m',
      'uvicorn',
      'main:app',
      '--host',
      '127.0.0.1',
      '--port',
      '8000',
      '--app-dir',
      'backend'
    ], {
      cwd: projectRoot,
      env,
      windowsHide: true
    })
  }

  backendProcess.stdout?.on('data', data => console.log('Backend:', data.toString()))
  backendProcess.stderr?.on('data', data => console.log('Backend:', data.toString()))
  backendProcess.on('error', error => console.error('Backend error:', error))
}

function backendIsReady() {
  return new Promise(resolve => {
    const request = http.get('http://127.0.0.1:8000/api/health', response => {
      response.resume()
      resolve(response.statusCode === 200)
    })

    request.setTimeout(1500, () => {
      request.destroy()
      resolve(false)
    })

    request.on('error', () => resolve(false))
  })
}

async function waitForBackend() {
  for (let attempt = 0; attempt < 90; attempt++) {
    if (await backendIsReady()) return true
    await new Promise(resolve => setTimeout(resolve, 1000))
  }

  return false
}

async function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1450,
    height: 920,
    minWidth: 1000,
    minHeight: 700,
    show: false,
    title: 'Tiny LLM - Study Assistant',
    backgroundColor: '#f7f9fc',
    autoHideMenuBar: true,
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true
    }
  })

  mainWindow.once('ready-to-show', () => {
    mainWindow.show()
    mainWindow.maximize()
  })

  if (app.isPackaged) {
    await mainWindow.loadFile(path.join(__dirname, 'dist', 'index.html'))
  } else {
    await mainWindow.loadURL('http://127.0.0.1:5173')
  }
}

app.whenReady().then(async () => {
  try {
    prepareUserData()
    startBackend()

    const ready = await waitForBackend()

    if (!ready) {
      console.error('Backend did not become ready within 90 seconds.')
    }

    await createWindow()
  } catch (error) {
    console.error('Application startup failed:', error)
    app.quit()
  }
})

app.on('before-quit', () => {
  if (backendProcess && !backendProcess.killed) {
    backendProcess.kill()
  }
})

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit()
})

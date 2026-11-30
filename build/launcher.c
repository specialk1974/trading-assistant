// Trading Assistant.exe - single-file launcher.
// The app (portable Python runtime + code) is a zip appended to this exe.
// First run: unpacks it to %LOCALAPPDATA%\TradingAssistant\<VERSION> with Windows' built-in tar.exe.
// Every run: starts runtime\pythonw.exe app\run.py from there.
#define UNICODE
#define _UNICODE
#include <windows.h>
#include <stdio.h>
#include <wchar.h>

#ifndef APP_VERSION
#define APP_VERSION L"v1"
#endif
static const char MAGIC[8] = {'T','A','P','A','Y','L','D','1'};

static wchar_t g_self[MAX_PATH], g_base[MAX_PATH], g_target[MAX_PATH];
static volatile LONG g_done = 0;
static DWORD g_err = 0;
static wchar_t g_errmsg[512];

static int exists(const wchar_t *p) { return GetFileAttributesW(p) != INVALID_FILE_ATTRIBUTES; }

static void fail(const wchar_t *what) {
    g_err = GetLastError();
    swprintf(g_errmsg, 512, L"%ls (error %lu)", what, g_err);
    if (!g_err) g_err = 1;
}

static DWORD WINAPI extract(LPVOID unused) {
    wchar_t tmpdir[MAX_PATH], zip[MAX_PATH], staging[MAX_PATH], cmd[2048], sys[MAX_PATH];
    HANDLE in = CreateFileW(g_self, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, 0, NULL);
    if (in == INVALID_HANDLE_VALUE) { fail(L"Can't read the program file"); goto done; }
    LARGE_INTEGER size; GetFileSizeEx(in, &size);
    char tail[16]; DWORD got;
    LARGE_INTEGER pos; pos.QuadPart = size.QuadPart - 16;
    SetFilePointerEx(in, pos, NULL, FILE_BEGIN);
    if (!ReadFile(in, tail, 16, &got, NULL) || got != 16 || memcmp(tail + 8, MAGIC, 8) != 0) {
        SetLastError(0); fail(L"The download looks incomplete. Please download it again"); CloseHandle(in); goto done;
    }
    unsigned long long plen; memcpy(&plen, tail, 8);
    pos.QuadPart = size.QuadPart - 16 - (LONGLONG)plen;
    SetFilePointerEx(in, pos, NULL, FILE_BEGIN);

    GetTempPathW(MAX_PATH, tmpdir);
    swprintf(zip, MAX_PATH, L"%lsTradingAssistant-%ls.zip", tmpdir, APP_VERSION);
    HANDLE out = CreateFileW(zip, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_TEMPORARY, NULL);
    if (out == INVALID_HANDLE_VALUE) { fail(L"Can't write a temporary file"); CloseHandle(in); goto done; }
    static char buf[1 << 20];
    unsigned long long left = plen;
    while (left) {
        DWORD want = left > sizeof(buf) ? sizeof(buf) : (DWORD)left, w;
        if (!ReadFile(in, buf, want, &got, NULL) || !got) break;
        WriteFile(out, buf, got, &w, NULL);
        left -= got;
    }
    CloseHandle(out); CloseHandle(in);
    if (left) { SetLastError(0); fail(L"Couldn't unpack the app"); goto done; }

    swprintf(staging, MAX_PATH, L"%ls.unpacking", g_target);
    CreateDirectoryW(g_base, NULL);
    CreateDirectoryW(staging, NULL);
    GetSystemDirectoryW(sys, MAX_PATH);
    swprintf(cmd, 2048, L"\"%ls\\tar.exe\" -xf \"%ls\" -C \"%ls\"", sys, zip, staging);
    STARTUPINFOW si = {sizeof(si)}; PROCESS_INFORMATION pi;
    if (!CreateProcessW(NULL, cmd, NULL, NULL, FALSE, CREATE_NO_WINDOW, NULL, NULL, &si, &pi)) {
        fail(L"Windows' tar.exe is missing (needs Windows 10 or 11)"); goto done;
    }
    WaitForSingleObject(pi.hProcess, INFINITE);
    DWORD code = 1; GetExitCodeProcess(pi.hProcess, &code);
    CloseHandle(pi.hProcess); CloseHandle(pi.hThread);
    DeleteFileW(zip);
    if (code != 0) { SetLastError(code); fail(L"Unpacking failed"); goto done; }
    if (!MoveFileW(staging, g_target)) { fail(L"Couldn't finish setup"); goto done; }
done:
    InterlockedExchange(&g_done, 1);
    return 0;
}

static LRESULT CALLBACK wndproc(HWND h, UINT m, WPARAM w, LPARAM l) {
    if (m == WM_TIMER && g_done) { DestroyWindow(h); return 0; }
    if (m == WM_DESTROY) { PostQuitMessage(0); return 0; }
    return DefWindowProcW(h, m, w, l);
}

static void first_run_setup(HINSTANCE inst) {
    WNDCLASSW wc = {0};
    wc.lpfnWndProc = wndproc; wc.hInstance = inst; wc.lpszClassName = L"TASetup";
    wc.hbrBackground = (HBRUSH)(COLOR_WINDOW + 1); wc.hCursor = LoadCursor(NULL, IDC_WAIT);
    RegisterClassW(&wc);
    int W = 420, H = 120;
    HWND win = CreateWindowExW(WS_EX_TOPMOST, L"TASetup", L"Trading Assistant",
                               WS_CAPTION | WS_VISIBLE, (GetSystemMetrics(SM_CXSCREEN) - W) / 2,
                               (GetSystemMetrics(SM_CYSCREEN) - H) / 2, W, H, NULL, NULL, inst, NULL);
    CreateWindowW(L"STATIC", L"Setting up Trading Assistant...\nThis only happens the first time (about 30 seconds).",
                  WS_CHILD | WS_VISIBLE | SS_CENTER, 10, 20, W - 20, 50, win, NULL, inst, NULL);
    SetTimer(win, 1, 200, NULL);
    CreateThread(NULL, 0, extract, NULL, 0, NULL);
    MSG msg;
    while (GetMessageW(&msg, NULL, 0, 0) > 0) { TranslateMessage(&msg); DispatchMessageW(&msg); }
}

int WINAPI wWinMain(HINSTANCE inst, HINSTANCE prev, PWSTR args, int show) {
    HANDLE mutex = CreateMutexW(NULL, TRUE, L"TradingAssistantLauncher");
    if (GetLastError() == ERROR_ALREADY_EXISTS) return 0;  // already starting

    GetModuleFileNameW(NULL, g_self, MAX_PATH);
    wchar_t local[MAX_PATH];
    if (!GetEnvironmentVariableW(L"LOCALAPPDATA", local, MAX_PATH)) return 1;
    swprintf(g_base, MAX_PATH, L"%ls\\TradingAssistant", local);
    swprintf(g_target, MAX_PATH, L"%ls\\%ls", g_base, APP_VERSION);

    wchar_t runpy[MAX_PATH];
    swprintf(runpy, MAX_PATH, L"%ls\\app\\run.py", g_target);
    if (!exists(runpy)) {
        first_run_setup(inst);
        if (g_err || !exists(runpy)) {
            wchar_t m[700];
            swprintf(m, 700, L"Setup didn't finish:\n%ls\n\nTry again, or download Trading Assistant.exe again.", g_errmsg);
            MessageBoxW(NULL, m, L"Trading Assistant", MB_ICONERROR);
            return 1;
        }
    }

    wchar_t rt[MAX_PATH], path[8192], old[6000], v[MAX_PATH], exe[MAX_PATH], cmd[1024];
    swprintf(rt, MAX_PATH, L"%ls\\runtime", g_target);
    old[0] = 0; GetEnvironmentVariableW(L"PATH", old, 6000);
    swprintf(path, 8192, L"%ls;%ls\\Library\\bin;%ls\\DLLs;%ls", rt, rt, rt, old);
    SetEnvironmentVariableW(L"PATH", path);
    swprintf(v, MAX_PATH, L"%ls\\Library\\lib\\tcl8.6", rt); SetEnvironmentVariableW(L"TCL_LIBRARY", v);
    swprintf(v, MAX_PATH, L"%ls\\Library\\lib\\tk8.6", rt);  SetEnvironmentVariableW(L"TK_LIBRARY", v);
    SetEnvironmentVariableW(L"PYTHONHOME", rt);
    SetEnvironmentVariableW(L"PYTHONNOUSERSITE", L"1");
    SetEnvironmentVariableW(L"PYTHONPATH", NULL);
    SetEnvironmentVariableW(L"CONDA_DLL_SEARCH_MODIFICATION_ENABLE", L"1");

    swprintf(exe, MAX_PATH, L"%ls\\pythonw.exe", rt);
    swprintf(cmd, 1024, L"\"%ls\" \"%ls\"", exe, runpy);
    STARTUPINFOW si = {sizeof(si)}; PROCESS_INFORMATION pi;
    if (!CreateProcessW(exe, cmd, NULL, NULL, FALSE, 0, NULL, g_target, &si, &pi)) {
        MessageBoxW(NULL, L"Couldn't start the app. Try downloading Trading Assistant.exe again.",
                    L"Trading Assistant", MB_ICONERROR);
        return 1;
    }
    CloseHandle(pi.hProcess); CloseHandle(pi.hThread);
    ReleaseMutex(mutex);
    return 0;
}

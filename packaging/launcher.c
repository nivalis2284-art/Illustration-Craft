/* Portable amd64 command. Preserve the caller's directory and Unicode argv. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <wchar.h>

typedef int (__cdecl *PythonMain)(int, wchar_t **);

int wmain(int argc, wchar_t **argv) {
    static wchar_t base[32768], dll[32768], exe[32768];
    DWORD len = GetModuleFileNameW(NULL, base, 32768);
    if (!len || len > 32690) return 121;
    wchar_t *end = wcsrchr(base, L'\\');
    if (!end) return 121;
    *end = 0;
    swprintf_s(dll, 32768, L"%ls\\runtime\\python312.dll", base);
    swprintf_s(exe, 32768, L"%ls\\runtime\\python.exe", base);
    HMODULE lib = LoadLibraryExW(dll, NULL, LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_SYSTEM32);
    if (!lib) {
        fwprintf(stderr, L"Cannot load the bundled Python runtime (Windows error %lu). Extract the complete ZIP.\n", GetLastError());
        return 122;
    }
    PythonMain run = (PythonMain)GetProcAddress(lib, "Py_Main");
    if (!run) return 123;
    wchar_t **args = calloc((size_t)argc + 7, sizeof(wchar_t *));
    if (!args) return 124;
    int i = 0;
    args[i++] = exe;
    args[i++] = L"-I";
    args[i++] = L"-B";
    args[i++] = L"-X";
    args[i++] = L"utf8";
    args[i++] = L"-m";
    args[i++] = L"illustration_craft";
    for (int n=1; n<argc; n++) args[i++] = argv[n];
    int result = run(i, args);
    free(args);
    return result;
}

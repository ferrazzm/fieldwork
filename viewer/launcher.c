#define UNICODE
#define _UNICODE
#include <windows.h>
#include <wchar.h>
int WINAPI wWinMain(HINSTANCE inst,HINSTANCE prev,PWSTR args,int show) {
    wchar_t base[32768], exe[32768], script[32768];
    DWORD len=GetModuleFileNameW(NULL,base,32768);
    if(!len || len>=32768) return 1;
    wchar_t *slash=wcsrchr(base,L'\\');
    if(!slash) return 1;
    *slash=0;
    if(swprintf(exe,32768,L"%ls\\runtime\\win\\pythonw.exe",base)<0 ||
       swprintf(script,32768,L"%ls\\viewer\\start.py",base)<0) return 1;
    size_t n=wcslen(exe)+wcslen(script)+wcslen(args)+24;
    wchar_t *cmd=calloc(n,sizeof(wchar_t));
    if(!cmd) return 1;
    swprintf(cmd,n,L"\"%ls\" -I -B \"%ls\" %ls",exe,script,args);
    STARTUPINFOW si={sizeof(si)};
    PROCESS_INFORMATION pi={0};
    BOOL ok=CreateProcessW(exe,cmd,NULL,NULL,FALSE,0,NULL,NULL,&si,&pi);
    free(cmd);
    if(!ok){MessageBoxW(NULL,L"Extract the entire fieldwork ZIP and open fieldwork.exe again.",L"fieldwork",MB_ICONERROR);return 1;}
    CloseHandle(pi.hThread);CloseHandle(pi.hProcess);return 0;
}

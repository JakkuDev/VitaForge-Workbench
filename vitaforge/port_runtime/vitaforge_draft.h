/* Added by a VitaForge draft build. The build includes this before each of the game's source files, so that
 * the game's calls to these SDL functions go through vitaforge_draft.c. The game's files are not changed, and
 * SDL itself is not affected. SPDX-License-Identifier: MIT */
#define SDL_CreateRenderer vfd_CreateRenderer
#define SDL_CreateWindowAndRenderer vfd_CreateWindowAndRenderer
#define SDL_DestroyRenderer vfd_DestroyRenderer
#define SDL_DestroyWindow vfd_DestroyWindow
#define SDL_SetWindowSize vfd_SetWindowSize
#define SDL_SetWindowFullscreen vfd_SetWindowFullscreen
#define SDL_SetRenderTarget vfd_SetRenderTarget
#define SDL_GetRenderTarget vfd_GetRenderTarget
#define SDL_DestroyTexture vfd_DestroyTexture
#define SDL_RenderPresent vfd_RenderPresent
#define SDL_RenderSetLogicalSize vfd_RenderSetLogicalSize
#define SDL_RenderGetLogicalSize vfd_RenderGetLogicalSize
#define SDL_GetMouseState vfd_GetMouseState
#define SDL_CreateCursor vfd_CreateCursor
#define SDL_SetCursor vfd_SetCursor
#define SDL_PollEvent vfd_PollEvent
#define SDL_WaitEvent vfd_WaitEvent
#define SDL_WaitEventTimeout vfd_WaitEventTimeout
#define SDL_PumpEvents vfd_PumpEvents
#define SDL_NumJoysticks vfd_NumJoysticks
#define SDL_JoystickOpen vfd_JoystickOpen
#define SDL_IsGameController vfd_IsGameController
#define SDL_GameControllerOpen vfd_GameControllerOpen

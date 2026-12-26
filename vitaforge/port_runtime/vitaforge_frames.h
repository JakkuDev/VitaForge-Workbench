/* Added by a VitaForge draft build. See vitaforge_frames.c. SPDX-License-Identifier: MIT */
void vfd_frames_start(void); /* when SDL has made a renderer; not if it failed, as an earlier one may still be in use */
void vfd_frame_shown(void);  /* after each SDL_RenderPresent */

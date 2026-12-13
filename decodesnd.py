import pygame
import time

from quincy_formats.snd import snd_to_pcm16

def play_snd(file_path):
    pygame.mixer.pre_init(frequency=16000, size=-16, channels=1)
    pygame.init()

    with open(file_path, 'rb') as f:
        raw_data = f.read()

    sound = pygame.mixer.Sound(buffer=snd_to_pcm16(raw_data))

    channel = sound.play()
    while channel.get_busy():
        pygame.time.wait(100)

    pygame.quit()

play_snd('S01.snd')

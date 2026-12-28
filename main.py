from __future__ import annotations

import pygame

from game import Action, FIXED_DT, FPS, HEIGHT, WIDTH, Game, GameState, Renderer


def read_action(keys):
    return Action(
        left=keys[pygame.K_LEFT] or keys[pygame.K_a],
        right=keys[pygame.K_RIGHT] or keys[pygame.K_d],
        jump=keys[pygame.K_SPACE] or keys[pygame.K_UP] or keys[pygame.K_w],
        run=keys[pygame.K_LSHIFT] or keys[pygame.K_RSHIFT],
        fire=keys[pygame.K_f] or keys[pygame.K_x],
    )


def main() -> int:
    pygame.init()
    screen = pygame.display.set_mode((WIDTH, HEIGHT))
    pygame.display.set_caption("Super Mario World")
    clock = pygame.time.Clock()
    renderer = Renderer(screen)
    game = Game()
    running, paused = True, False
    accumulator = 0.0

    while running:
        frame_time = min(clock.tick(FPS) / 1000.0, 0.25)
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
                continue
            if event.type != pygame.KEYDOWN:
                continue
            key = event.key
            if paused:
                if key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_ESCAPE, pygame.K_p):
                    paused = False
                elif key == pygame.K_r:
                    game.restart_level()
                    accumulator = 0.0
                    paused = False
                elif key == pygame.K_q:
                    running = False
            elif key in (pygame.K_ESCAPE, pygame.K_p) and game.state in (GameState.PLAYING, GameState.DEAD):
                paused = True
            elif key == pygame.K_ESCAPE and game.state is GameState.GAME_OVER:
                running = False
            elif key == pygame.K_r and game.state in (GameState.PLAYING, GameState.DEAD):
                game.restart_level()
                accumulator = 0.0
            elif key in (pygame.K_RETURN, pygame.K_KP_ENTER) and game.state in (
                GameState.COMPLETED,
                GameState.GAME_OVER,
            ):
                game.reset()
                accumulator = 0.0
        if not running:
            break
        if not paused:
            action = read_action(pygame.key.get_pressed())
            accumulator += frame_time
            while accumulator >= FIXED_DT:
                game.step(action)
                accumulator -= FIXED_DT
            if game.state is GameState.GAME_OVER:
                accumulator = 0.0
        if paused:
            renderer.draw_pause(game)
        else:
            renderer.draw(game)
        pygame.display.flip()
    pygame.quit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

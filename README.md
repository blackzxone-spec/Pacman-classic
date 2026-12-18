# Pac-Man — классическая аркада

Клон классического Pac-Man на Python + pygame: синий лабиринт с двойными стенами,
мигающие точки, жёлтый Покеман, три призрака (Blinky/Pinky/Inky), жизни, счёт
и рекорд.

## Запуск

```sh
python pacman.py
```

Зависимости: Python 3 и pygame (Arch/CachyOS: `sudo pacman -S python-pygame`).
Звук необязателен (нужен pygame.mixer / SDL_mixer; без него игра работает без звука).

## Управление

| Клавиша | Действие |
|---|---|
| стрелки / WASD | движение |
| P | пауза |
| R | рестарт после проигрыша |
| Esc | выход |

## Файлы

- `pacman.py` — игра (один файл, ~660 строк)
- `icon.png` — иконка
- `docs/screenshot.png` — скриншот
- `highscore.json` — рекорд (личные данные, в git не попадает — исключён через `.gitignore`)

## Скриншот

![Скриншот](docs/screenshot.png)
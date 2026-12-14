"""Container cleanup must succeed before callers can report success."""
import subprocess


def remove_container(name: str) -> None:
    try:
        subprocess.run(['docker', 'rm', '-f', name], capture_output=True, timeout=10)
        check = subprocess.run(
            ['docker', 'container', 'ls', '-aq', '--filter', f'name=^/{name}$'],
            capture_output=True, text=True, timeout=10,
        )
        if check.returncode != 0 or check.stdout.strip():
            raise RuntimeError('Container cleanup could not be verified')
    except (OSError, subprocess.TimeoutExpired, RuntimeError) as error:
        raise RuntimeError(f'Sandbox cleanup failed for {name}: {error}') from error

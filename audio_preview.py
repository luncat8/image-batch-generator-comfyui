"""One reusable, in-process audio preview player for the Tk gallery.

The optional ``just-playback`` package wraps miniaudio. Keep a single Playback
instance for the life of the gallery and load each selected file into that
instance; there is no per-click subprocess or competing player process.
"""

from pathlib import Path


class AudioPlaybackUnavailable(RuntimeError):
	"""Raised when the optional playback backend is not installed."""


class ReusableAudioPlayer:
	"""Lazily create and reuse one native Playback instance."""

	def __init__(self, playback_factory=None):
		self._playback_factory = playback_factory
		self._player = None
		self.path = None

	def _get_player(self):
		if self._player is None:
			factory = self._playback_factory
			if factory is None:
				try:
					from just_playback import Playback
				except ImportError as error:
					raise AudioPlaybackUnavailable(
						"Audio preview needs just-playback. Install it with "
						"python -m pip install -r requirements-audio.txt.") from error
				factory = Playback
			self._player = factory()
		return self._player

	def play(self, path):
		"""Replace the current track and start the requested one."""
		target = Path(path)
		player = self._get_player()
		if self.path is not None:
			player.stop()
			self.path = None
		player.load_file(str(target))
		player.play()
		self.path = target

	def stop(self):
		"""Synchronously stop playback while retaining the reusable player."""
		if self._player is None:
			self.path = None
			return
		self._player.stop()
		self.path = None

	@property
	def playing(self):
		"""Whether the selected track is currently audible."""
		if self._player is None or self.path is None:
			return False
		return bool(self._player.playing)

	def close(self):
		"""Release the native device and decoder at gallery shutdown."""
		player, self._player = self._player, None
		self.path = None
		if player is not None:
			player.close()

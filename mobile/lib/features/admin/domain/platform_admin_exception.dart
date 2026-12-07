/// A failure the platform console can show to the administrator. [message] is safe to display: it is
/// either the server's own explanation or a fixed sentence, never transport or stack-trace text.
class PlatformAdminException implements Exception {
  const PlatformAdminException(this.message);

  final String message;

  @override
  String toString() => message;
}

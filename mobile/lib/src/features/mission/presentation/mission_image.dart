part of 'mission_screen.dart';

/// Fetch signed images without session headers, URL logging or a disk cache.
class _MissionImage extends StatefulWidget {
  const _MissionImage({super.key, required this.alt, required this.url});
  final String alt;
  final String? url;
  @override
  State<_MissionImage> createState() => _MissionImageState();
}

class _MissionImageState extends State<_MissionImage> {
  CancelToken? cancel;
  Uint8List? bytes;
  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void didUpdateWidget(_MissionImage old) {
    super.didUpdateWidget(old);
    if (old.url != widget.url) {
      cancel?.cancel();
      bytes = null;
      _load();
    }
  }

  Future<void> _load() async {
    final uri = Uri.tryParse(widget.url ?? '');
    if (uri == null ||
        uri.scheme != 'https' ||
        uri.host.isEmpty ||
        uri.userInfo.isNotEmpty) {
      return;
    }
    final token = cancel = CancelToken();
    final client = Dio();
    client.options.connectTimeout = const Duration(seconds: 8);
    try {
      final response = await client.getUri<ResponseBody>(
        uri,
        cancelToken: token,
        options: Options(
          responseType: ResponseType.stream,
          followRedirects: false,
          receiveTimeout: const Duration(seconds: 8),
        ),
      );
      if (!const {
        'image/png',
        'image/jpeg',
        'image/webp',
      }.contains(response.headers.value('content-type')?.split(';').first)) {
        return;
      }
      final buffer = BytesBuilder(copy: false);
      await for (final chunk in response.data!.stream) {
        if (buffer.length + chunk.length > 5 * 1024 * 1024) return;
        buffer.add(chunk);
      }
      if (mounted && !token.isCancelled) {
        setState(() => bytes = buffer.takeBytes());
      }
    } catch (_) {
      // Keep the text alternative even if the signed reference expired.
    } finally {
      client.close(force: true);
    }
  }

  @override
  void dispose() {
    cancel?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final image = bytes;
    if (image == null) return Text(widget.alt);
    return ClipRRect(
      borderRadius: MemoraRadii.control,
      child: Image.memory(
        image,
        cacheWidth: 1024,
        fit: BoxFit.contain,
        semanticLabel: widget.alt,
        errorBuilder: (_, _, _) => Text(widget.alt),
      ),
    );
  }
}

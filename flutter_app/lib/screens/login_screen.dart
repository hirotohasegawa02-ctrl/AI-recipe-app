import "package:flutter/material.dart";

import "../api/api_client.dart";
import "receipt_confirmation_screen.dart";

class LoginScreen extends StatefulWidget {
  const LoginScreen({
    super.key,
    required this.api,
    required this.onAuthed,
    this.onPreviewMyPage,
  });

  final ApiClient api;
  final ValueChanged<String> onAuthed;
  final VoidCallback? onPreviewMyPage;

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final _name = TextEditingController();
  final _pin = TextEditingController();
  final _email = TextEditingController();
  bool _busy = false;
  String? _error;

  @override
  void dispose() {
    _name.dispose();
    _pin.dispose();
    _email.dispose();
    super.dispose();
  }

  Future<void> _run(Future<Map<String, dynamic>> Function() action) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final data = await action();
      widget.api.token = data["token"] as String?;
      final name = (data["display_name"] as String?)?.trim().isNotEmpty == true
          ? data["display_name"] as String
          : _name.text.trim();
      widget.onAuthed(name);
    } catch (err) {
      setState(() => _error = err.toString());
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text("Smart Kitchen")),
      body: ListView(
        padding: const EdgeInsets.all(24),
        children: [
          TextField(
            controller: _name,
            decoration: const InputDecoration(
              labelText: "表示名",
              hintText: "ログインと画面に出す名前は同じです",
            ),
          ),
          TextField(
            controller: _pin,
            decoration: const InputDecoration(labelText: "暗証キー"),
            obscureText: true,
          ),
          TextField(
            controller: _email,
            decoration: const InputDecoration(labelText: "メール（新規登録時）"),
            keyboardType: TextInputType.emailAddress,
          ),
          const SizedBox(height: 12),
          if (_error != null) Text(_error!, style: const TextStyle(color: Colors.red)),
          FilledButton(
            onPressed: _busy
                ? null
                : () => _run(
                      () => widget.api.login(displayName: _name.text.trim(), pin: _pin.text),
                    ),
            child: const Text("ログイン"),
          ),
          OutlinedButton(
            onPressed: _busy
                ? null
                : () => _run(
                      () => widget.api.register(
                        displayName: _name.text.trim(),
                        pin: _pin.text,
                        email: _email.text.trim(),
                      ),
                    ),
            child: const Text("新規登録"),
          ),
          TextButton(
            onPressed: _busy ? null : widget.onPreviewMyPage,
            child: const Text("ログインせずにマイページを見る"),
          ),
          TextButton(
            onPressed: _busy
                ? null
                : () {
                    Navigator.of(context).push(
                      MaterialPageRoute(
                        builder: (_) => const ReceiptConfirmationScreen(),
                      ),
                    );
                  },
            child: const Text("レシート確認画面を見る"),
          ),
        ],
      ),
    );
  }
}

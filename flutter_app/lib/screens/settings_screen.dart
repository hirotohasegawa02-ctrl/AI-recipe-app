import "package:flutter/material.dart";

import "../api/api_client.dart";
import "../data/household_options.dart";

class SettingsScreen extends StatefulWidget {
  const SettingsScreen({super.key, required this.api});

  final ApiClient api;

  @override
  State<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends State<SettingsScreen> {
  final Map<String, bool> _flags = {
    for (final option in householdCustomOptions) option.key: false,
  };
  final _displayName = TextEditingController();
  String _cookingSkill = "普通";
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _displayName.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    try {
      final data = await widget.api.householdSettings();
      Map<String, dynamic> me = {};
      try {
        me = await widget.api.me();
      } catch (_) {}
      setState(() {
        for (final option in householdCustomOptions) {
          _flags[option.key] = data[option.key] == true;
        }
        final name = "${me["display_name"] ?? me["username"] ?? ""}";
        if (name.isNotEmpty) _displayName.text = name;
        final skill = "${me["cooking_skill"] ?? "普通"}";
        _cookingSkill = ["苦手", "普通", "得意"].contains(skill) ? skill : "普通";
      });
    } catch (err) {
      setState(() => _error = err.toString());
    }
  }

  Future<void> _save() async {
    try {
      await widget.api.saveHousehold(_flags);
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text("世帯の食事方針を保存しました")),
      );
    } catch (err) {
      setState(() => _error = err.toString());
    }
  }

  @override
  Widget build(BuildContext context) {
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        TextField(
          controller: _displayName,
          decoration: const InputDecoration(labelText: "表示名"),
        ),
        const SizedBox(height: 8),
        OutlinedButton(
          onPressed: () async {
            try {
              await widget.api.updateDisplayName(_displayName.text.trim());
              if (!mounted) return;
              ScaffoldMessenger.of(context).showSnackBar(
                const SnackBar(content: Text("表示名を更新しました")),
              );
            } catch (err) {
              setState(() => _error = err.toString());
            }
          },
          child: const Text("表示名を保存"),
        ),
        const SizedBox(height: 16),
        const Text("料理スキル", style: TextStyle(fontWeight: FontWeight.bold)),
        const SizedBox(height: 4),
        const Text("「苦手」にすると、手順の切り方をタップしてガイド画像が見られます。"),
        const SizedBox(height: 8),
        Wrap(
          spacing: 8,
          children: [
            for (final skill in ["苦手", "普通", "得意"])
              ChoiceChip(
                label: Text(skill),
                selected: _cookingSkill == skill,
                onSelected: (_) async {
                  setState(() => _cookingSkill = skill);
                  try {
                    await widget.api.updateProfile({"cooking_skill": skill});
                  } catch (err) {
                    setState(() => _error = err.toString());
                  }
                },
              ),
          ],
        ),
        const SizedBox(height: 16),
        const Text("世帯カスタマイズ", style: TextStyle(fontWeight: FontWeight.bold)),
        const SizedBox(height: 8),
        Wrap(
          spacing: 8,
          children: [
            for (final option in householdCustomOptions)
              FilterChip(
                label: Text(option.label),
                selected: _flags[option.key] == true,
                onSelected: (value) => setState(() => _flags[option.key] = value),
              ),
          ],
        ),
        const SizedBox(height: 16),
        FilledButton(onPressed: _save, child: const Text("保存する")),
        if (_error != null) Text(_error!, style: const TextStyle(color: Colors.red)),
      ],
    );
  }
}

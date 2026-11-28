import "package:flutter/material.dart";
import "package:flutter/services.dart";

import "../api/api_client.dart";
import "../data/household_options.dart";
import "../data/my_page_mock.dart";

class CookingNotesScreen extends StatelessWidget {
  const CookingNotesScreen({super.key, required this.notes});

  final List<CookNoteMock> notes;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Scaffold(
      appBar: AppBar(title: const Text("自分の調理ノート")),
      body: ListView.separated(
        padding: const EdgeInsets.fromLTRB(24, 16, 24, 40),
        itemCount: notes.length + 1,
        separatorBuilder: (_, __) => const SizedBox(height: 12),
        itemBuilder: (context, index) {
          if (index == 0) {
            return Text(
              "作った直後の「味・量・難易度」を、次の一皿のメモとして残せます。",
              style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                    color: scheme.onSurface.withOpacity(0.68),
                    height: 1.5,
                  ),
            );
          }
          final note = notes[index - 1];
          return Card(
            elevation: 0,
            color: scheme.surface,
            shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(20),
              side: BorderSide(color: scheme.outline.withOpacity(0.12)),
            ),
            child: Padding(
              padding: const EdgeInsets.fromLTRB(18, 16, 18, 16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Expanded(
                        child: Text(
                          note.recipeName,
                          style: const TextStyle(
                            fontSize: 17,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                      Text(
                        note.dateLabel,
                        style: TextStyle(
                          color: scheme.onSurface.withOpacity(0.55),
                          fontSize: 12,
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 8),
                  Text(
                    "★" * note.stars + "☆" * (5 - note.stars),
                    style: TextStyle(color: scheme.primary, letterSpacing: 1.4),
                  ),
                  const SizedBox(height: 12),
                  Wrap(
                    spacing: 8,
                    runSpacing: 8,
                    children: [
                      _NoteChip(label: "量 ${note.portion}"),
                      _NoteChip(label: "味 ${note.taste}"),
                      _NoteChip(label: "難易度 ${note.difficulty}"),
                    ],
                  ),
                  if (note.comment.isNotEmpty) ...[
                    const SizedBox(height: 12),
                    Text(note.comment, style: const TextStyle(height: 1.45)),
                  ],
                ],
              ),
            ),
          );
        },
      ),
    );
  }
}

class HouseholdCustomPage extends StatefulWidget {
  const HouseholdCustomPage({super.key, required this.api});

  final ApiClient api;

  @override
  State<HouseholdCustomPage> createState() => _HouseholdCustomPageState();
}

class _HouseholdCustomPageState extends State<HouseholdCustomPage> {
  final Map<String, bool> _flags = {
    for (final option in householdCustomOptions) option.key: option.key == "low_carb",
  };
  bool _loading = true;
  String? _hint;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final data = await widget.api.householdSettings();
      if (!mounted) return;
      setState(() {
        for (final option in householdCustomOptions) {
          _flags[option.key] = data[option.key] == true;
        }
        _loading = false;
        _hint = null;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _loading = false;
        _hint = "サーバー未接続のため、モック値を表示しています。";
      });
    }
  }

  Future<void> _save() async {
    try {
      await widget.api.saveHousehold(_flags);
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text("世帯の食事方針を保存しました")),
      );
    } catch (_) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text("モックとして保存しました（後でサーバーへ同期できます）")),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text("世帯カスタマイズ")),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(24, 16, 24, 40),
        children: [
          const Text(
            "買い物リストとAI提案の前提になります。家族で共有している方針だけ、オンにしてください。",
            style: TextStyle(height: 1.5),
          ),
          if (_hint != null) ...[
            const SizedBox(height: 12),
            Text(_hint!, style: TextStyle(color: Theme.of(context).colorScheme.outline)),
          ],
          const SizedBox(height: 20),
          if (_loading) const LinearProgressIndicator(),
          for (final option in householdCustomOptions)
            SwitchListTile(
              contentPadding: EdgeInsets.zero,
              title: Text(option.label),
              value: _flags[option.key] == true,
              onChanged: (value) => setState(() => _flags[option.key] = value),
            ),
          const SizedBox(height: 12),
          FilledButton(onPressed: _save, child: const Text("保存する")),
        ],
      ),
    );
  }
}

class NgAndSeasoningPage extends StatefulWidget {
  const NgAndSeasoningPage({super.key});

  @override
  State<NgAndSeasoningPage> createState() => _NgAndSeasoningPageState();
}

class _NgAndSeasoningPageState extends State<NgAndSeasoningPage> {
  final Set<String> _ng = {};
  final Set<String> _owned = {"塩", "砂糖", "しょうゆ", "みりん", "料理酒", "酢", "油", "こしょう"};

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text("NG食材と常備調味料")),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(24, 16, 24, 40),
        children: [
          Text(
            "絶対NG",
            style: Theme.of(context).textTheme.titleMedium?.copyWith(fontWeight: FontWeight.w700),
          ),
          const SizedBox(height: 4),
          const Text("オンにした食材は、提案と買い物から外します。"),
          const SizedBox(height: 12),
          ...mockNgFoods.map(
            (name) => CheckboxListTile(
              contentPadding: EdgeInsets.zero,
              title: Text(name),
              value: _ng.contains(name),
              onChanged: (value) {
                setState(() {
                  if (value == true) {
                    _ng.add(name);
                  } else {
                    _ng.remove(name);
                  }
                });
              },
            ),
          ),
          const SizedBox(height: 20),
          Text(
            "常備調味料",
            style: Theme.of(context).textTheme.titleMedium?.copyWith(fontWeight: FontWeight.w700),
          ),
          const SizedBox(height: 4),
          const Text("オンの調味料は、買い足しリストに出しません。"),
          const SizedBox(height: 12),
          ...mockSeasonings.map(
            (name) => CheckboxListTile(
              contentPadding: EdgeInsets.zero,
              title: Text(name),
              value: _owned.contains(name),
              onChanged: (value) {
                setState(() {
                  if (value == true) {
                    _owned.add(name);
                  } else {
                    _owned.remove(name);
                  }
                });
              },
            ),
          ),
          const SizedBox(height: 12),
          FilledButton(
            onPressed: () => ScaffoldMessenger.of(context).showSnackBar(
              const SnackBar(content: Text("モックとして保存しました")),
            ),
            child: const Text("保存する"),
          ),
        ],
      ),
    );
  }
}

class FamilyGroupPage extends StatelessWidget {
  const FamilyGroupPage({super.key, required this.members, required this.inviteCode});

  final List<FamilyMemberMock> members;
  final String inviteCode;

  String get inviteUrl => "https://localhost:8502/?group_invite=$inviteCode";

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Scaffold(
      appBar: AppBar(title: const Text("ファミリーグループ")),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(24, 16, 24, 40),
        children: [
          const Text("在庫・献立カレンダー・食事方針を、同じキッチンのメンバーと共有します。"),
          const SizedBox(height: 8),
          Text(
            "名前では入れません。招待リンクを共有し、相手が開いて「参加する」を許可したときだけグループに入ります。",
            style: TextStyle(color: scheme.onSurface.withOpacity(0.68), height: 1.5),
          ),
          const SizedBox(height: 20),
          Card(
            elevation: 0,
            color: scheme.primaryContainer.withOpacity(0.45),
            shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(20)),
            child: Padding(
              padding: const EdgeInsets.all(18),
              child: Row(
                children: [
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        const Text("招待リンク", style: TextStyle(fontWeight: FontWeight.w700)),
                        const SizedBox(height: 4),
                        Text(inviteUrl, style: const TextStyle(fontSize: 13, height: 1.4)),
                      ],
                    ),
                  ),
                  IconButton(
                    onPressed: () async {
                      await Clipboard.setData(ClipboardData(text: inviteUrl));
                      if (!context.mounted) return;
                      ScaffoldMessenger.of(context).showSnackBar(
                        const SnackBar(content: Text("招待リンクをコピーしました")),
                      );
                    },
                    icon: const Icon(Icons.copy_rounded),
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 20),
          ...members.map(
            (member) => ListTile(
              contentPadding: EdgeInsets.zero,
              leading: CircleAvatar(
                backgroundColor: scheme.secondaryContainer,
                child: Text(member.name.substring(0, 1)),
              ),
              title: Text(member.name),
              subtitle: Text(member.role),
              trailing: member.you ? const Text("あなた") : null,
            ),
          ),
          const SizedBox(height: 8),
          OutlinedButton.icon(
            onPressed: () async {
              await Clipboard.setData(ClipboardData(text: inviteUrl));
              if (!context.mounted) return;
              ScaffoldMessenger.of(context).showSnackBar(
                const SnackBar(content: Text("招待リンクをコピーしました。相手に送ってください")),
              );
            },
            icon: const Icon(Icons.link_outlined),
            label: const Text("招待リンクをコピー"),
          ),
        ],
      ),
    );
  }
}

class ProfileSettingsPage extends StatefulWidget {
  const ProfileSettingsPage({super.key, required this.api, this.displayName = ""});

  final ApiClient api;
  final String displayName;

  @override
  State<ProfileSettingsPage> createState() => _ProfileSettingsPageState();
}

class _ProfileSettingsPageState extends State<ProfileSettingsPage> {
  late final TextEditingController _displayName;
  String _gender = mockGenders.first;
  String _age = "30代";
  String _activity = mockActivities[1];

  @override
  void initState() {
    super.initState();
    _displayName = TextEditingController(text: widget.displayName);
  }

  @override
  void dispose() {
    _displayName.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text("プロフィール情報")),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(24, 16, 24, 40),
        children: [
          const Text("表示名はログイン名と同じです。性別・年代・活動量はカロリー目安に使います。"),
          const SizedBox(height: 20),
          TextField(
            controller: _displayName,
            decoration: const InputDecoration(labelText: "表示名", border: OutlineInputBorder()),
          ),
          const SizedBox(height: 16),
          DropdownButtonFormField<String>(
            value: _gender,
            decoration: const InputDecoration(labelText: "性別", border: OutlineInputBorder()),
            items: [
              for (final item in mockGenders)
                DropdownMenuItem(value: item, child: Text(item)),
            ],
            onChanged: (value) => setState(() => _gender = value ?? _gender),
          ),
          const SizedBox(height: 16),
          DropdownButtonFormField<String>(
            value: _age,
            decoration: const InputDecoration(labelText: "年代", border: OutlineInputBorder()),
            items: [
              for (final item in mockAgeGroups)
                DropdownMenuItem(value: item, child: Text(item)),
            ],
            onChanged: (value) => setState(() => _age = value ?? _age),
          ),
          const SizedBox(height: 16),
          DropdownButtonFormField<String>(
            value: _activity,
            decoration: const InputDecoration(
              labelText: "身体活動レベル",
              border: OutlineInputBorder(),
            ),
            items: [
              for (final item in mockActivities)
                DropdownMenuItem(value: item, child: Text(item)),
            ],
            onChanged: (value) => setState(() => _activity = value ?? _activity),
          ),
          const SizedBox(height: 20),
          FilledButton(
            onPressed: () async {
              try {
                if (_displayName.text.trim().isNotEmpty) {
                  await widget.api.updateDisplayName(_displayName.text.trim());
                }
                if (!context.mounted) return;
                ScaffoldMessenger.of(context).showSnackBar(
                  const SnackBar(content: Text("表示名を保存しました")),
                );
              } catch (err) {
                if (!context.mounted) return;
                ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(err.toString())));
              }
            },
            child: const Text("保存する"),
          ),
        ],
      ),
    );
  }
}

class AccountPage extends StatelessWidget {
  const AccountPage({
    super.key,
    required this.displayName,
    required this.onLogout,
  });

  final String displayName;
  final VoidCallback onLogout;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text("アカウント管理")),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(24, 16, 24, 40),
        children: [
          ListTile(
            contentPadding: EdgeInsets.zero,
            leading: const Icon(Icons.badge_outlined),
            title: const Text("表示名"),
            subtitle: Text(displayName),
          ),
          const Divider(height: 32),
          ListTile(
            contentPadding: EdgeInsets.zero,
            leading: const Icon(Icons.logout),
            title: const Text("ログアウト"),
            subtitle: const Text("この端末のログイン状態を解除します"),
            onTap: () async {
              final ok = await showDialog<bool>(
                context: context,
                builder: (context) => AlertDialog(
                  title: const Text("ログアウトしますか？"),
                  content: const Text("在庫や献立はアカウントに残ります。"),
                  actions: [
                    TextButton(
                      onPressed: () => Navigator.pop(context, false),
                      child: const Text("キャンセル"),
                    ),
                    FilledButton(
                      onPressed: () => Navigator.pop(context, true),
                      child: const Text("ログアウト"),
                    ),
                  ],
                ),
              );
              if (ok == true) onLogout();
            },
          ),
        ],
      ),
    );
  }
}

class RecipePreviewPage extends StatelessWidget {
  const RecipePreviewPage({super.key, required this.recipe});

  final RecentCookMock recipe;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Scaffold(
      appBar: AppBar(title: Text(recipe.name)),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(24, 16, 24, 40),
        children: [
          AspectRatio(
            aspectRatio: 16 / 10,
            child: DecoratedBox(
              decoration: BoxDecoration(
                color: recipe.tone.withOpacity(0.18),
                borderRadius: BorderRadius.circular(24),
              ),
              child: Center(
                child: Text(recipe.emoji, style: const TextStyle(fontSize: 72)),
              ),
            ),
          ),
          const SizedBox(height: 20),
          Text(
            recipe.name,
            style: Theme.of(context).textTheme.headlineSmall?.copyWith(
                  fontWeight: FontWeight.w800,
                ),
          ),
          const SizedBox(height: 6),
          Text(
            recipe.kcal > 0
                ? "${recipe.whenLabel} ／ 1人あたり ${recipe.kcal} kcal"
                : recipe.whenLabel,
            style: TextStyle(color: scheme.onSurface.withOpacity(0.64)),
          ),
          if (recipe.memo.isNotEmpty) ...[
            const SizedBox(height: 20),
            const Text("この料理のメモ", style: TextStyle(fontWeight: FontWeight.w700)),
            const SizedBox(height: 8),
            Text(recipe.memo),
          ],
          const SizedBox(height: 24),
          FilledButton.icon(
            onPressed: () {
              Navigator.pop(context);
              ScaffoldMessenger.of(context).showSnackBar(
                SnackBar(content: Text("「${recipe.name}」をもう一度作る準備をしました")),
              );
            },
            icon: const Icon(Icons.replay_rounded),
            label: const Text("もう一度作る"),
          ),
        ],
      ),
    );
  }
}

class _NoteChip extends StatelessWidget {
  const _NoteChip({required this.label});

  final String label;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
      decoration: BoxDecoration(
        color: scheme.secondaryContainer.withOpacity(0.7),
        borderRadius: BorderRadius.circular(999),
      ),
      child: Text(label, style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w600)),
    );
  }
}

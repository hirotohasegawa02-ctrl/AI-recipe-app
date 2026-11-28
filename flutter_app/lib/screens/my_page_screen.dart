import "dart:math" as math;

import "package:flutter/material.dart";

import "../api/api_client.dart";
import "../data/my_page_mock.dart";
import "my_page_destinations.dart";

class MyPageScreen extends StatelessWidget {
  const MyPageScreen({
    super.key,
    required this.api,
    required this.onLogout,
    this.displayName = "ゲスト",
  });

  final ApiClient api;
  final VoidCallback onLogout;
  final String displayName;

  @override
  Widget build(BuildContext context) {
    final mock = buildMyPageMock(displayName: displayName);
    final scheme = Theme.of(context).colorScheme;
    return CustomScrollView(
      slivers: [
        SliverPadding(
          padding: const EdgeInsets.fromLTRB(24, 12, 24, 8),
          sliver: SliverToBoxAdapter(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  "おかえりなさい、${mock.displayName}",
                  style: Theme.of(context).textTheme.headlineSmall?.copyWith(
                        fontWeight: FontWeight.w800,
                        letterSpacing: -0.4,
                      ),
                ),
                const SizedBox(height: 6),
                Text(
                  "今日の台所を、ひとつ楽にする。",
                  style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                        color: scheme.onSurface.withOpacity(0.62),
                      ),
                ),
              ],
            ),
          ),
        ),
        SliverPadding(
          padding: const EdgeInsets.fromLTRB(24, 12, 24, 0),
          sliver: SliverToBoxAdapter(child: _MbtiHeroCard(mbti: mock.mbti)),
        ),
        SliverPadding(
          padding: const EdgeInsets.fromLTRB(24, 16, 24, 0),
          sliver: SliverToBoxAdapter(child: _StatsRow(mock: mock)),
        ),
        SliverPadding(
          padding: const EdgeInsets.fromLTRB(24, 16, 24, 0),
          sliver: SliverToBoxAdapter(child: _WeekStreakCard(mock: mock)),
        ),
        SliverPadding(
          padding: const EdgeInsets.fromLTRB(24, 28, 24, 8),
          sliver: SliverToBoxAdapter(
            child: _SectionHead(
              title: "実績バッジ",
              caption: "次のバッジまであと${mock.nextBadgeMealsLeft}食",
            ),
          ),
        ),
        SliverToBoxAdapter(child: _BadgeScroller(badges: mock.badges)),
        SliverPadding(
          padding: const EdgeInsets.fromLTRB(24, 32, 24, 8),
          sliver: const SliverToBoxAdapter(
            child: _SectionHead(
              title: "マイライブラリ",
              caption: "作ったもの・好きなものへ、すぐ戻る",
            ),
          ),
        ),
        SliverToBoxAdapter(
          child: _RecentScroller(
            recipes: mock.recent,
            onOpen: (recipe) => Navigator.of(context).push(
              MaterialPageRoute<void>(
                builder: (_) => RecipePreviewPage(recipe: recipe),
              ),
            ),
          ),
        ),
        SliverPadding(
          padding: const EdgeInsets.fromLTRB(24, 20, 24, 0),
          sliver: SliverToBoxAdapter(
            child: _FavoritesCard(
              favorites: mock.favorites,
              onOpen: (item) => Navigator.of(context).push(
                MaterialPageRoute<void>(
                  builder: (_) => RecipePreviewPage(
                    recipe: RecentCookMock(
                      id: item.id,
                      name: item.name,
                      whenLabel: item.subtitle,
                      emoji: item.emoji,
                      kcal: 0,
                      tone: scheme.primary,
                    ),
                  ),
                ),
              ),
            ),
          ),
        ),
        SliverPadding(
          padding: const EdgeInsets.fromLTRB(24, 32, 24, 8),
          sliver: const SliverToBoxAdapter(
            child: _SectionHead(
              title: "コントロールルーム",
              caption: "普段はしまっておく設定",
            ),
          ),
        ),
        SliverPadding(
          padding: const EdgeInsets.fromLTRB(24, 0, 24, 48),
          sliver: SliverToBoxAdapter(
            child: _ControlRoom(
              api: api,
              mock: mock,
              onLogout: onLogout,
            ),
          ),
        ),
      ],
    );
  }
}

class _SectionHead extends StatelessWidget {
  const _SectionHead({required this.title, this.caption});

  final String title;
  final String? caption;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          title,
          style: Theme.of(context).textTheme.titleLarge?.copyWith(
                fontWeight: FontWeight.w800,
                letterSpacing: -0.3,
              ),
        ),
        if (caption != null) ...[
          const SizedBox(height: 4),
          Text(
            caption!,
            style: Theme.of(context).textTheme.bodySmall?.copyWith(
                  color: Theme.of(context).colorScheme.onSurface.withOpacity(0.58),
                ),
          ),
        ],
      ],
    );
  }
}

class _MbtiHeroCard extends StatelessWidget {
  const _MbtiHeroCard({required this.mbti});

  final FoodMbtiMock mbti;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Container(
      padding: const EdgeInsets.fromLTRB(22, 22, 22, 20),
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(28),
        gradient: LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: [
            scheme.primary,
            Color.lerp(scheme.primary, const Color(0xFF1B3D2F), 0.35)!,
            const Color(0xFF16352A),
          ],
        ),
        boxShadow: [
          BoxShadow(
            color: scheme.primary.withOpacity(0.28),
            blurRadius: 28,
            offset: const Offset(0, 14),
          ),
        ],
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Container(
                width: 72,
                height: 72,
                alignment: Alignment.center,
                decoration: BoxDecoration(
                  color: Colors.white.withOpacity(0.14),
                  borderRadius: BorderRadius.circular(24),
                ),
                child: Text(mbti.emoji, style: const TextStyle(fontSize: 36)),
              ),
              const SizedBox(width: 16),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      "食のMBTI",
                      style: TextStyle(
                        color: Colors.white.withOpacity(0.78),
                        fontSize: 12,
                        fontWeight: FontWeight.w600,
                        letterSpacing: 1.2,
                      ),
                    ),
                    const SizedBox(height: 4),
                    Text(
                      mbti.code,
                      style: const TextStyle(
                        color: Colors.white,
                        fontSize: 34,
                        fontWeight: FontWeight.w800,
                        letterSpacing: 4,
                        height: 1,
                      ),
                    ),
                    const SizedBox(height: 6),
                    Text(
                      mbti.charTitle,
                      style: const TextStyle(
                        color: Colors.white,
                        fontWeight: FontWeight.w700,
                        fontSize: 15,
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ),
          const SizedBox(height: 18),
          Container(
            width: double.infinity,
            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
            decoration: BoxDecoration(
              color: Colors.white.withOpacity(0.12),
              borderRadius: BorderRadius.circular(16),
            ),
            child: Text(
              "あなたの食生活は${mbti.nickname}タイプ！",
              style: const TextStyle(
                color: Colors.white,
                fontWeight: FontWeight.w700,
                height: 1.35,
              ),
            ),
          ),
          const SizedBox(height: 10),
          Text(
            mbti.catchcopy,
            style: TextStyle(
              color: Colors.white.withOpacity(0.82),
              height: 1.45,
            ),
          ),
          const SizedBox(height: 16),
          Row(
            children: [
              for (final letter in mbti.letters)
                Expanded(
                  child: Padding(
                    padding: EdgeInsets.only(
                      right: letter == mbti.letters.last ? 0 : 8,
                    ),
                    child: Container(
                      padding: const EdgeInsets.symmetric(vertical: 10),
                      decoration: BoxDecoration(
                        color: Colors.white.withOpacity(0.1),
                        borderRadius: BorderRadius.circular(14),
                      ),
                      child: Column(
                        children: [
                          Text(
                            letter.code,
                            style: const TextStyle(
                              color: Colors.white,
                              fontWeight: FontWeight.w800,
                              fontSize: 16,
                            ),
                          ),
                          const SizedBox(height: 2),
                          Text(
                            letter.ja,
                            textAlign: TextAlign.center,
                            style: TextStyle(
                              color: Colors.white.withOpacity(0.75),
                              fontSize: 9,
                              height: 1.2,
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
                ),
            ],
          ),
        ],
      ),
    );
  }
}

class _StatsRow extends StatelessWidget {
  const _StatsRow({required this.mock});

  final MyPageMock mock;

  @override
  Widget build(BuildContext context) {
    return Row(
      children: [
        Expanded(
          child: _PlainCard(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  "累計調理",
                  style: TextStyle(
                    color: Theme.of(context).colorScheme.onSurface.withOpacity(0.58),
                    fontWeight: FontWeight.w600,
                    fontSize: 12,
                  ),
                ),
                const SizedBox(height: 10),
                Text(
                  "${mock.totalMeals}",
                  style: const TextStyle(
                    fontSize: 40,
                    fontWeight: FontWeight.w800,
                    height: 1,
                    letterSpacing: -1.2,
                  ),
                ),
                const SizedBox(height: 4),
                Text(
                  "食　${mock.milestoneLabel}",
                  style: TextStyle(
                    color: Theme.of(context).colorScheme.primary,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ],
            ),
          ),
        ),
        const SizedBox(width: 12),
        Expanded(
          child: _PlainCard(
            child: Column(
              children: [
                SizedBox(
                  width: 88,
                  height: 88,
                  child: CustomPaint(
                    painter: _RingPainter(
                      progress: mock.monthProgress,
                      track: Theme.of(context).colorScheme.primary.withOpacity(0.14),
                      fill: Theme.of(context).colorScheme.primary,
                    ),
                    child: Center(
                      child: Text(
                        "${mock.monthCookedDays}",
                        style: const TextStyle(
                          fontWeight: FontWeight.w800,
                          fontSize: 22,
                        ),
                      ),
                    ),
                  ),
                ),
                const SizedBox(height: 10),
                const Text(
                  "今月の自炊",
                  style: TextStyle(fontWeight: FontWeight.w700),
                ),
                const SizedBox(height: 2),
                Text(
                  "${mock.monthCookedDays} / ${mock.monthDayCount}日",
                  style: TextStyle(
                    color: Theme.of(context).colorScheme.onSurface.withOpacity(0.62),
                    fontSize: 13,
                  ),
                ),
              ],
            ),
          ),
        ),
      ],
    );
  }
}

class _WeekStreakCard extends StatelessWidget {
  const _WeekStreakCard({required this.mock});

  final MyPageMock mock;

  @override
  Widget build(BuildContext context) {
    const labels = ["月", "火", "水", "木", "金", "土", "日"];
    final scheme = Theme.of(context).colorScheme;
    return _PlainCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              const Expanded(
                child: Text("連続記録", style: TextStyle(fontWeight: FontWeight.w700)),
              ),
              Text(
                "${mock.streakDays}日連続",
                style: TextStyle(
                  color: scheme.primary,
                  fontWeight: FontWeight.w800,
                ),
              ),
            ],
          ),
          const SizedBox(height: 16),
          Row(
            children: [
              for (var i = 0; i < mock.week.length; i++)
                Expanded(
                  child: Column(
                    children: [
                      AnimatedContainer(
                        duration: const Duration(milliseconds: 240),
                        width: 34,
                        height: 34,
                        alignment: Alignment.center,
                        decoration: BoxDecoration(
                          shape: BoxShape.circle,
                          color: mock.week[i].cooked
                              ? scheme.primary
                              : scheme.primary.withOpacity(0.08),
                        ),
                        child: mock.week[i].cooked
                            ? const Icon(Icons.check_rounded, color: Colors.white, size: 16)
                            : Text(
                                "${mock.week[i].date.day}",
                                style: TextStyle(
                                  fontSize: 11,
                                  color: scheme.onSurface.withOpacity(0.45),
                                ),
                              ),
                      ),
                      const SizedBox(height: 6),
                      Text(
                        labels[mock.week[i].date.weekday - 1],
                        style: TextStyle(
                          fontSize: 11,
                          color: scheme.onSurface.withOpacity(0.5),
                        ),
                      ),
                    ],
                  ),
                ),
            ],
          ),
        ],
      ),
    );
  }
}

class _BadgeScroller extends StatelessWidget {
  const _BadgeScroller({required this.badges});

  final List<BadgeMock> badges;

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      height: 148,
      child: ListView.separated(
        padding: const EdgeInsets.symmetric(horizontal: 24),
        scrollDirection: Axis.horizontal,
        itemCount: badges.length,
        separatorBuilder: (_, __) => const SizedBox(width: 12),
        itemBuilder: (context, index) {
          final badge = badges[index];
          final scheme = Theme.of(context).colorScheme;
          return Container(
            width: 128,
            padding: const EdgeInsets.all(14),
            decoration: BoxDecoration(
              color: badge.unlocked
                  ? scheme.primaryContainer.withOpacity(0.55)
                  : scheme.surface,
              borderRadius: BorderRadius.circular(22),
              border: Border.all(
                color: badge.unlocked
                    ? scheme.primary.withOpacity(0.18)
                    : scheme.outline.withOpacity(0.12),
              ),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Opacity(
                  opacity: badge.unlocked ? 1 : 0.38,
                  child: Text(badge.emoji, style: const TextStyle(fontSize: 28)),
                ),
                const Spacer(),
                Text(
                  badge.title,
                  style: TextStyle(
                    fontWeight: FontWeight.w800,
                    fontSize: 13,
                    color: badge.unlocked ? scheme.onSurface : scheme.onSurface.withOpacity(0.45),
                  ),
                ),
                const SizedBox(height: 2),
                Text(
                  badge.caption,
                  style: TextStyle(
                    fontSize: 11,
                    color: scheme.onSurface.withOpacity(0.55),
                  ),
                ),
              ],
            ),
          );
        },
      ),
    );
  }
}

class _RecentScroller extends StatelessWidget {
  const _RecentScroller({required this.recipes, required this.onOpen});

  final List<RecentCookMock> recipes;
  final ValueChanged<RecentCookMock> onOpen;

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      height: 214,
      child: ListView.builder(
        padding: const EdgeInsets.symmetric(horizontal: 24),
        scrollDirection: Axis.horizontal,
        itemCount: recipes.length,
        itemBuilder: (context, index) {
          final recipe = recipes[index];
          return Padding(
            padding: EdgeInsets.only(right: index == recipes.length - 1 ? 0 : 12),
            child: _RecentCard(recipe: recipe, onOpen: () => onOpen(recipe)),
          );
        },
      ),
    );
  }
}

class _RecentCard extends StatelessWidget {
  const _RecentCard({required this.recipe, required this.onOpen});

  final RecentCookMock recipe;
  final VoidCallback onOpen;

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      width: 168,
      child: Material(
        color: Colors.transparent,
        child: InkWell(
          borderRadius: BorderRadius.circular(24),
          onTap: onOpen,
          child: Ink(
            decoration: BoxDecoration(
              borderRadius: BorderRadius.circular(24),
              color: Theme.of(context).colorScheme.surface,
              border: Border.all(
                color: Theme.of(context).colorScheme.outline.withOpacity(0.1),
              ),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Container(
                  height: 108,
                  width: double.infinity,
                  alignment: Alignment.center,
                  decoration: BoxDecoration(
                    color: recipe.tone.withOpacity(0.16),
                    borderRadius: const BorderRadius.vertical(top: Radius.circular(24)),
                  ),
                  child: Text(recipe.emoji, style: const TextStyle(fontSize: 42)),
                ),
                Padding(
                  padding: const EdgeInsets.fromLTRB(12, 10, 12, 12),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        recipe.name,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(fontWeight: FontWeight.w800),
                      ),
                      const SizedBox(height: 2),
                      Text(
                        recipe.whenLabel,
                        style: TextStyle(
                          fontSize: 11,
                          color: Theme.of(context).colorScheme.onSurface.withOpacity(0.55),
                        ),
                      ),
                      const SizedBox(height: 8),
                      Text(
                        "もう一度作る",
                        style: TextStyle(
                          color: Theme.of(context).colorScheme.primary,
                          fontWeight: FontWeight.w700,
                          fontSize: 12,
                        ),
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _FavoritesCard extends StatelessWidget {
  const _FavoritesCard({
    required this.favorites,
    required this.onOpen,
  });

  final List<FavoriteMock> favorites;
  final ValueChanged<FavoriteMock> onOpen;

  @override
  Widget build(BuildContext context) {
    return _PlainCard(
      padding: EdgeInsets.zero,
      child: Column(
        children: [
          for (var i = 0; i < favorites.length; i++) ...[
            ListTile(
              contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
              leading: CircleAvatar(
                backgroundColor: Theme.of(context).colorScheme.secondaryContainer,
                child: Text(favorites[i].emoji),
              ),
              title: Text(favorites[i].name, style: const TextStyle(fontWeight: FontWeight.w700)),
              subtitle: Text(favorites[i].subtitle),
              trailing: const Icon(Icons.chevron_right_rounded),
              onTap: () => onOpen(favorites[i]),
            ),
            if (i != favorites.length - 1)
              Divider(height: 1, indent: 72, color: Theme.of(context).dividerColor.withOpacity(0.4)),
          ],
        ],
      ),
    );
  }
}

class _SoftTile extends StatelessWidget {
  const _SoftTile({
    required this.icon,
    required this.title,
    required this.subtitle,
    required this.onTap,
  });

  final IconData icon;
  final String title;
  final String subtitle;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return _PlainCard(
      padding: EdgeInsets.zero,
      child: ListTile(
        contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
        leading: Icon(icon),
        title: Text(title, style: const TextStyle(fontWeight: FontWeight.w700)),
        subtitle: Text(subtitle),
        trailing: const Icon(Icons.chevron_right_rounded),
        onTap: onTap,
      ),
    );
  }
}

class _ControlRoom extends StatelessWidget {
  const _ControlRoom({
    required this.api,
    required this.mock,
    required this.onLogout,
  });

  final ApiClient api;
  final MyPageMock mock;
  final VoidCallback onLogout;

  @override
  Widget build(BuildContext context) {
    final tiles = [
      (
        Icons.tune_rounded,
        "世帯カスタマイズ",
        "糖質オフ・子供向け・減塩・高タンパク",
        () => Navigator.push(
              context,
              MaterialPageRoute<void>(builder: (_) => HouseholdCustomPage(api: api)),
            ),
      ),
      (
        Icons.no_food_outlined,
        "絶対NG食材 / 常備調味料",
        "提案と買い物リストの前提",
        () => Navigator.push(
              context,
              MaterialPageRoute<void>(builder: (_) => const NgAndSeasoningPage()),
            ),
      ),
      (
        Icons.groups_2_outlined,
        "ファミリーグループ設定",
        "リンクを共有し、相手が許可したときだけ参加",
        () => Navigator.push(
              context,
              MaterialPageRoute<void>(
                builder: (_) => FamilyGroupPage(
                  members: mock.members,
                  inviteCode: mock.inviteCode,
                ),
              ),
            ),
      ),
      (
        Icons.person_outline,
        "プロフィール情報",
        "性別・活動量（基礎代謝のベース）",
        () => Navigator.push(
              context,
              MaterialPageRoute<void>(
                builder: (_) => ProfileSettingsPage(api: api, displayName: mock.displayName),
              ),
            ),
      ),
      (
        Icons.manage_accounts_outlined,
        "アカウント管理",
        "ログアウトなどの基本操作",
        () => Navigator.push(
              context,
              MaterialPageRoute<void>(
                builder: (_) => AccountPage(
                  displayName: mock.displayName,
                  onLogout: () {
                    Navigator.pop(context);
                    onLogout();
                  },
                ),
              ),
            ),
      ),
    ];

    return _PlainCard(
      padding: EdgeInsets.zero,
      child: Column(
        children: [
          for (var i = 0; i < tiles.length; i++) ...[
            ListTile(
              contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 6),
              leading: Icon(tiles[i].$1),
              title: Text(tiles[i].$2, style: const TextStyle(fontWeight: FontWeight.w700)),
              subtitle: Text(tiles[i].$3),
              trailing: const Icon(Icons.chevron_right_rounded),
              onTap: tiles[i].$4,
            ),
            if (i != tiles.length - 1)
              Divider(height: 1, indent: 72, color: Theme.of(context).dividerColor.withOpacity(0.4)),
          ],
        ],
      ),
    );
  }
}

class _PlainCard extends StatelessWidget {
  const _PlainCard({required this.child, this.padding});

  final Widget child;
  final EdgeInsetsGeometry? padding;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: double.infinity,
      padding: padding ?? const EdgeInsets.all(18),
      decoration: BoxDecoration(
        color: Theme.of(context).colorScheme.surface,
        borderRadius: BorderRadius.circular(24),
        border: Border.all(
          color: Theme.of(context).colorScheme.outline.withOpacity(0.1),
        ),
      ),
      child: child,
    );
  }
}

class _RingPainter extends CustomPainter {
  const _RingPainter({
    required this.progress,
    required this.track,
    required this.fill,
  });

  final double progress;
  final Color track;
  final Color fill;

  @override
  void paint(Canvas canvas, Size size) {
    final stroke = size.width * 0.12;
    final rect = Rect.fromLTWH(stroke / 2, stroke / 2, size.width - stroke, size.height - stroke);
    final trackPaint = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = stroke
      ..color = track
      ..strokeCap = StrokeCap.round;
    final fillPaint = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = stroke
      ..color = fill
      ..strokeCap = StrokeCap.round;
    canvas.drawArc(rect, 0, math.pi * 2, false, trackPaint);
    canvas.drawArc(rect, -math.pi / 2, math.pi * 2 * progress.clamp(0, 1), false, fillPaint);
  }

  @override
  bool shouldRepaint(covariant _RingPainter oldDelegate) {
    return oldDelegate.progress != progress || oldDelegate.fill != fill;
  }
}

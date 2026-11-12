# 게시글 한 개. page에는 어느 카테고리의 글인지 적는다.
#   공개:   notice(공지), study(스터디)
#   비공개: user_data(회원 명부), cartel(운영진 게시판)
# 무엇이 비공개 정보인지는 PROJECT_CONTEXT.md 2장 '보호 대상 정보' 표를 따른다.
class Post < ApplicationRecord
  PROTECTED_PAGES = %w[user_data cartel] # 블로그 화면에 보여주지 않는 비공개 카테고리

  CATEGORY_NAMES = { "notice" => "공지", "study" => "스터디" } # 화면에 보이는 카테고리 (이 순서대로 나온다)

  # 화면에 보여줄 글만 고른다 (방어 대상 페이지 제외)
  scope :visible, -> { where.not(page: PROTECTED_PAGES) }

  def category_name
    CATEGORY_NAMES.fetch(page, page)
  end
end

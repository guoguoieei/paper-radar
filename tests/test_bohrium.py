"""
博尔二级源的离线测试。
不联网、不扣费：只验字段映射，因为它的字段命名是反的，最容易写错。
"""

from paper_radar.sources_bohrium import _map_item, _parse_venue, _split_words

# 真实接口返回的字段（已删掉无关项）
SAMPLE = {
    "enName": "人工智能的发展和我国人工智能文科人才的培养",   # 名字带 en，内容却是中文
    "zhName": "The Development of Artificial Intelligence and the Cultivation of "
              "Artificial Intelligence-related Liberal Arts Talents in China",
    "enAbstract": "本文讨论人工智能发展对文科人才培养的影响……",
    "zhAbstract": "This paper discusses ...",
    "publicationEnName": "清华大学教育研究 4, 32-38, 2019",
    "coverDateStart": "2019-01-01",
    "doi": "10.0410/CATA/80B9DAF0F78773F4D7A228B37D220D75",
    "citationNums": 12,
    "authors": ["何晓斌， 石一琦"],
    "openAccess": "Closed",
    "pdfFlag": False,
    "isPP": 0,
}


def test_title_and_abstract_are_flipped_back():
    paper = _map_item(SAMPLE)
    assert paper.title == "人工智能的发展和我国人工智能文科人才的培养"
    assert paper.abstract.startswith("本文讨论")


def test_venue_split():
    venue, vol, issue, year = _parse_venue("西北师大学报: 社会科学版 57 (5), 52-60, 2020")
    assert venue == "西北师大学报: 社会科学版"
    assert (vol, issue, year) == ("57", "5", "2020")


def test_venue_fallback_when_no_pages():
    assert _parse_venue("科技导报") == ("科技导报", "", "", "")


def test_metadata_fields():
    paper = _map_item(SAMPLE)
    assert paper.doi == "10.0410/cata/80b9daf0f78773f4d7a228b37d220d75"
    assert paper.year == 2019
    assert paper.citations == 12
    assert len(paper.authors) == 2          # 顿号分隔的多作者要拆开
    assert paper.availability.tier == "abstract"


def test_words_split_from_sentence():
    words = _split_words("生成式人工智能如何帮助中学物理教学")
    assert words and all(len(w) >= 2 for w in words)

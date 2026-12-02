from app.services.commercial_source_parsers import parse_site_page


def test_official_attachment_shelf_only_belongs_to_its_neighbor():
    url = "https://hsa.sz.gov.cn/xwzx/zfcg/content/post_123.html"
    file_url = "https://hsa.sz.gov.cn/attachment/vendor.docx"
    shelf = f'<div class="article_pdf"><h3>相关附件</h3><a href="{file_url}">供应商表</a></div>'
    body = '<div class="table-responsive"><p>' + '本项目采购软件开发与培训服务。' * 5 + '</p></div>'
    sidebar = '<aside>' + shelf.replace("vendor", "other") + '</aside>'
    def urls(markup):
        doc = parse_site_page(markup, url, "shenzhen_hsa", expected="detail")["document"]
        assert doc["raw"] == markup
        return [a["url"] for a in doc["attachments"]]
    assert urls(body + shelf + sidebar) == [file_url]
    assert urls(body + shelf.replace("相关附件", "推荐下载") + sidebar) == []

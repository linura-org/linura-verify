// Each field witnesses a separate observable effect on the same input bytes.
macro_rules! observations {
    ($module:ident) => {{
        let mut bytes = [11, 22, 33, 44];
        let parent = $module::acquire(&bytes, 1, 3);
        let last = parent.as_ref().and_then(|p| p.read(2));
        let child = parent.as_ref().and_then(|p| p.subloan(1, 2));
        let inner = child.as_ref().and_then(|p| p.read(1));
        let present = parent.is_some();
        let success = $module::update(&mut bytes, 2, 77);
        let outside = $module::update(&mut bytes, 4, 99);
        (present, last, inner, success, outside, bytes)
    }};
}

fn main() {
    let baseline = observations!(v0);
    assert_eq!(
        baseline,
        (true, Some(44), Some(44), true, false, [11, 22, 77, 44])
    );
    assert_eq!(observations!(v1), baseline);
    assert_eq!(observations!(v2), baseline);
    assert_eq!(observations!(v3).1, None);
    assert!(!observations!(v4).0);
    assert_eq!(observations!(v5).1, Some(33));
    assert_eq!(observations!(v6).2, Some(33));
    assert_eq!(observations!(v7).2, None);
    assert_eq!(observations!(v8).1, Some(22));
    assert_eq!(observations!(v9).5, [99, 22, 33, 44]);
    assert_eq!(observations!(v10).5, [11, 22, 0, 44]);
    assert!(!observations!(v11).3);
    assert!(observations!(v12).4);
    assert_eq!(observations!(v13), baseline);
    println!("14 view controls");
}
